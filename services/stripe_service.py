import os
import uuid
from dataclasses import dataclass
from typing import Optional
import streamlit as st

try:
    import stripe
except ImportError:
    stripe = None


@dataclass
class StripeCheckoutResult:
    ok: bool
    mode: str  # "stripe_test" or "sandbox"
    session_id: str
    checkout_url: Optional[str] = None
    amount_usd: float = 0.0
    error_message: Optional[str] = None


def _get_secret(name: str, default: str = "") -> str:
    try:
        if name in st.secrets:
            return str(st.secrets[name]).strip()
    except Exception:
        pass
    return os.getenv(name, default).strip()


def is_stripe_configured() -> bool:
    key = _get_secret("STRIPE_SECRET_KEY")
    return bool(stripe is not None and key.startswith(("sk_test_", "sk_live_")))


def get_stripe_mode_label() -> str:
    key = _get_secret("STRIPE_SECRET_KEY")
    if stripe is not None and key.startswith("sk_live_"):
        return "Stripe Live Mode"
    if stripe is not None and key.startswith("sk_test_"):
        return "Stripe Test Mode (API Connected)"
    return "Stripe Pitch Sandbox"


def create_job_checkout_session(
    job_key: str,
    job_title: str,
    package_name: str,
    amount_usd: float,
) -> StripeCheckoutResult:
    """Create a real Stripe Checkout Session if STRIPE_SECRET_KEY is configured, else return a sandbox session."""
    secret_key = _get_secret("STRIPE_SECRET_KEY")
    base_url = _get_secret("APP_BASE_URL", "https://studioflow.streamlit.app").rstrip("/")

    if stripe is not None and secret_key.startswith(("sk_test_", "sk_live_")):
        try:
            stripe.api_key = secret_key
            unit_amount = max(50, int(round(amount_usd * 100)))  # Stripe minimum is 50 cents USD
            session = stripe.checkout.Session.create(
                mode="payment",
                payment_method_types=["card"],
                line_items=[
                    {
                        "price_data": {
                            "currency": "usd",
                            "unit_amount": unit_amount,
                            "product_data": {
                                "name": f"StudioFlow NG — {package_name}",
                                "description": f"High-resolution 300 DPI digital & print sheet unlock for '{job_title}'",
                            },
                        },
                        "quantity": 1,
                    }
                ],
                success_url=f"{base_url}/?stripe_status=success&job_key={job_key}&session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=f"{base_url}/?stripe_status=cancelled&job_key={job_key}",
                metadata={"job_key": job_key, "job_title": job_title, "package": package_name},
            )
            return StripeCheckoutResult(
                ok=True,
                mode="stripe_test",
                session_id=session.id,
                checkout_url=session.url,
                amount_usd=amount_usd,
            )
        except Exception as exc:
            return StripeCheckoutResult(
                ok=False,
                mode="stripe_test",
                session_id="",
                amount_usd=amount_usd,
                error_message=f"Stripe API error: {exc}",
            )

    # Pitch Sandbox fallback when no Stripe API key is attached
    fake_id = f"cs_test_sandbox_{uuid.uuid4().hex[:12]}"
    return StripeCheckoutResult(
        ok=True,
        mode="sandbox",
        session_id=fake_id,
        checkout_url=None,
        amount_usd=amount_usd,
    )


def verify_checkout_session(session_id: str) -> bool:
    """Verify a completed Stripe Checkout session via API (or accept sandbox test IDs)."""
    if not session_id:
        return False
    if session_id.startswith("cs_test_sandbox_"):
        return True

    secret_key = _get_secret("STRIPE_SECRET_KEY")
    if stripe is None or not secret_key.startswith(("sk_test_", "sk_live_")):
        return False

    try:
        stripe.api_key = secret_key
        session = stripe.checkout.Session.retrieve(session_id)
        return getattr(session, "payment_status", "") == "paid"
    except Exception:
        return False
