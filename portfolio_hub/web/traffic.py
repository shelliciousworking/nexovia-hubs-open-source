"""Bounded API admission using verified ingress or a signed browser session."""
import os
import math
import hmac
import secrets
from threading import Lock
from time import monotonic

from flask import jsonify, request, session

from portfolio_hub.features.owner_guard import ingress_address


DEFAULT_API_LIMITS = {"reads": 900, "writes": 180, "signin": 30}


def client_address():
    address = ingress_address()
    if address or os.getenv("RAILWAY_ENVIRONMENT_ID"):
        return address
    return request.remote_addr


class ApiBudget:
    def __init__(self):
        self.counts = {}
        self.key = secrets.token_bytes(32)
        self.last_cleanup = monotonic()
        self.limited = 0
        self.lock = Lock()

    def check(self, limits):
        managed_form=request.endpoint in ('guardian_signin','guardian_portal','guardian_settings','compromise_recovery','sso_settings','sso_gate','sso_finish','google_signin_start','google_signin_settings','google_signin_callback','google_signin_finish','access_login','create_account','creator_invitation','scout_page','professional_profile','profession_reviews','browsing_management','reader_account','offer_payment','payment_link_reviews','sales_catalogue','sales_inquiries')
        if not managed_form and not request.path.startswith("/api/"):
            return
        if session.get("owner") and request.endpoint in ("reset_action", "reset_status", "server_monitor"):
            return
        identity = (session.get("access_sid") or session.get("reader_session")
                    or (session.get("sid") if session.get("owner") else None)
                    or client_address() or session.get("csrf"))
        # Anonymous directory lookups may arrive before the first session cookie.
        # Their budget is separate from signed-in traffic.
        if not identity and request.endpoint in ('people_search','public_person','scout_page'):
            identity='anonymous-directory'
        if not identity:
            identity='anonymous-unidentified'

        now = monotonic()
        write = request.method not in ("GET", "HEAD", "OPTIONS")
        credential = request.endpoint in ('compromise_recovery','sso_settings','sso_gate','sso_finish','google_signin_start','google_signin_settings','google_signin_finish','access_login','create_account','creator_invitation') and write
        key = (hmac.digest(self.key,identity.encode(),'sha256'), 'sign-in' if credential else write)
        capacity = max(1,min(limits["writes"],limits["signin"]) if credential else limits["writes" if write else "reads"])
        with self.lock:
            if now-self.last_cleanup>=60:
                self.counts={k:v for k,v in self.counts.items() if now-v[1]<120}
                self.last_cleanup=now
            if key not in self.counts and len(self.counts)>=10000:
                retry=60
            else:
                tokens,last=self.counts.get(key,(capacity,now))
                tokens=min(capacity,tokens+(now-last)*capacity/60)
                if tokens>=1:
                    self.counts[key]=(tokens-1,now)
                    return
                self.counts[key]=(tokens,now)
                retry=max(1,math.ceil((1-tokens)*60/capacity))
            self.limited+=1
        return jsonify(error="Too many requests. Please try again shortly.",reason="traffic"),429,{"Retry-After":str(retry)}
