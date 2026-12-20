"""LLM provider layer. One interface, three backends: Gemini, OpenAI and an offline mock.

Every call returns a *validated Pydantic object*, never raw model text.
Transport errors are retried with exponential backoff; schema failures trigger one re-prompt.
"""
import json
import logging
import random
import re
import threading
import time
from abc import ABC, abstractmethod
from typing import Type, TypeVar

from pydantic import BaseModel, ValidationError

from .config import Settings
from .logger import LOGGER_NAME

logger = logging.getLogger(f"{LOGGER_NAME}.llm")
T = TypeVar("T", bound=BaseModel)


class LLMOutputError(Exception):
    """The model kept returning output that does not match the schema."""


def _strip_code_fences(raw: str) -> str:
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    return re.sub(r"\s*```$", "", raw).strip()


class LLMClient(ABC):
    def __init__(self, max_retries: int = 3, backoff_base: float = 2.0, requests_per_minute: int = 0):
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        # Client-side rate limiter shared by all threads (0 = unlimited)
        self._min_interval = 60.0 / requests_per_minute if requests_per_minute else 0.0
        self._rate_lock = threading.Lock()
        self._next_slot = 0.0

    def _wait_for_slot(self) -> None:
        """Space API calls out so we stay under the provider's requests-per-minute quota."""
        if not self._min_interval:
            return
        with self._rate_lock:
            now = time.monotonic()
            wait = max(0.0, self._next_slot - now)
            self._next_slot = max(now, self._next_slot) + self._min_interval
        if wait:
            time.sleep(wait)

    @staticmethod
    def _retry_after(exc: Exception):
        """Providers say 'Please retry in 18.5s' on 429 errors - honour it."""
        match = re.search(r"retry in ([\d.]+)s", str(exc), re.I)
        return float(match.group(1)) + 1 if match else None

    @abstractmethod
    def _complete_json(self, system: str, prompt: str, schema: Type[BaseModel]) -> str:
        """Return the model's JSON text for `schema`."""

    def _call_with_retries(self, system: str, prompt: str, schema: Type[BaseModel]) -> str:
        for attempt in range(1, self.max_retries + 1):
            self._wait_for_slot()
            try:
                return self._complete_json(system, prompt, schema)
            except Exception as exc:
                code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                if attempt == self.max_retries or code in (400, 401, 403, 404):
                    raise  # permanent errors (bad model/key/request) are never retried
                delay = self._retry_after(exc) or self.backoff_base ** attempt + random.uniform(0, 1)
                logger.warning("LLM call failed (%s). Retry %d/%d in %.1fs", str(exc)[:120], attempt, self.max_retries, delay)
                time.sleep(delay)
        raise RuntimeError("unreachable")

    def generate_structured(self, system: str, prompt: str, schema: Type[T]) -> T:
        """Call the model and validate the answer against `schema` (one corrective re-prompt)."""
        current_prompt = prompt
        last_error = None
        for validation_attempt in (1, 2):
            raw = self._call_with_retries(system, current_prompt, schema)
            try:
                return schema.model_validate_json(_strip_code_fences(raw))
            except ValidationError as exc:
                last_error = exc
                logger.warning("%s failed validation (attempt %d): %s", schema.__name__, validation_attempt, exc.errors()[:3])
                current_prompt = (
                    f"{prompt}\n\nYour previous JSON was rejected with these errors:\n{exc}\n"
                    "Return corrected JSON only."
                )
        raise LLMOutputError(f"{schema.__name__} validation failed twice: {last_error}")


class GeminiClient(LLMClient):
    def __init__(self, api_key: str, model: str, max_retries: int, requests_per_minute: int = 0):
        super().__init__(max_retries, requests_per_minute=requests_per_minute)
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self.model = model

    def _complete_json(self, system, prompt, schema):
        from google.genai import types

        response = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0.1,
            ),
        )
        if not response.text:
            raise RuntimeError("Gemini returned an empty response")
        return response.text


class OpenAIClient(LLMClient):
    def __init__(self, api_key: str, model: str, max_retries: int, requests_per_minute: int = 0):
        super().__init__(max_retries, requests_per_minute=requests_per_minute)
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key)
        self.model = model

    def _complete_json(self, system, prompt, schema):
        completions = self._client.chat.completions
        parse = getattr(completions, "parse", None) or self._client.beta.chat.completions.parse
        response = parse(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            response_format=schema,
            temperature=0.1,
        )
        content = response.choices[0].message.content
        if not content:
            raise RuntimeError("OpenAI returned an empty response (possible refusal)")
        return content


class MockClient(LLMClient):
    """Deterministic, rule-based stand-in so the pipeline and tests run offline with no API key."""

    def __init__(self):
        super().__init__(max_retries=1, backoff_base=0)

    @staticmethod
    def _between(text: str, start: str, end: str) -> str:
        match = re.search(re.escape(start) + r"(.*?)" + re.escape(end), text, re.S)
        return match.group(1).strip() if match else ""

    def _complete_json(self, system, prompt, schema):
        name = schema.__name__
        if name == "ComplaintCase":
            return json.dumps(self._extract(self._between(prompt, "<document>", "</document>")))
        data = json.loads(self._between(prompt, "<extracted_data>", "</extracted_data>"))
        if name == "CustomerEmail":
            who = data["customer_name"] or "Valued Customer"
            return json.dumps({
                "subject": f"Regarding your {data['complaint_category'].lower()} concern",
                "body": (f"Dear {who},\n\nThank you for contacting us. We understand your concern: "
                         f"{data['issue_description']}\n\nCurrent status: {data['case_status']}. "
                         f"{data['resolution_provided'] or 'Our team is reviewing your case.'}\n\nWe appreciate your patience."),
            })
        return json.dumps({
            "case_overview": f"{data['complaint_category']} case from {data['customer_name'] or 'an unnamed customer'}.",
            "key_issue": data["issue_description"],
            "action_taken": data["resolution_provided"] or "None recorded",
            "current_status": data["case_status"],
            "recommended_next_action": "Escalate and follow up with the customer."
            if data["escalation_required"] == "Yes" else "Confirm closure with the customer.",
        })

    @staticmethod
    def _extract(doc: str) -> dict:
        def field(label):
            m = re.search(rf"^\s*{label}\s*:\s*(.+)$", doc, re.I | re.M)
            return m.group(1).strip() if m else None

        email = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", doc)
        phone = re.search(r"\+?\d[\d\s-]{8,}\d", doc)
        low = doc.lower()
        is_complaint = not re.search(r"positive feedback|compliment", low)
        categories = [("charged|billing|invoice|payment", "Billing & Payment"),
                      ("deliver|courier|shipping", "Delivery Issue"),
                      ("damag|cracked|defect", "Product Defect"),
                      ("outage|app crash|crash", "Technical Support")]
        category = next((c for pat, c in categories if re.search(pat, low)), "Other")
        status_text = (field("Status") or "").lower()
        status = ("Escalated" if "escalat" in status_text else "Resolved" if "resolved" in status_text
                  else "Closed" if "closed" in status_text else "In Progress" if "progress" in status_text else "Open")
        return {
            "customer_name": field("Customer Name") or field("Customer"),
            "email": email.group(0) if email else None,
            "phone_number": phone.group(0).strip() if phone else None,
            "complaint_category": category,
            "issue_description": (field("Complaint Details") or field("Issue") or doc[:200]).strip(),
            "resolution_provided": field("Resolution"),
            "complaint": "Yes" if is_complaint else "No",
            "escalation_required": "Yes" if re.search(r"escalat(ed|ion required)|manager", low) else "No",
            "supporting_document_available": "Yes" if re.search(r"attached|screenshot", low) else "No",
            "case_status": status,
        }


def build_llm_client(settings: Settings) -> LLMClient:
    if settings.provider == "gemini":
        return GeminiClient(settings.gemini_api_key, settings.gemini_model, settings.max_retries, settings.requests_per_minute)
    if settings.provider == "openai":
        return OpenAIClient(settings.openai_api_key, settings.openai_model, settings.max_retries, settings.requests_per_minute)
    return MockClient()
