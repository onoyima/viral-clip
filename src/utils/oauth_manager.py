import base64
import hashlib
import secrets
from typing import Dict, Any
from urllib.parse import urlencode

import requests

from src.utils.config import Config
from src.utils.token_store import TokenStore


class OAuthManager:
    SCOPES = {
        "youtube": ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"],
        "facebook": ["pages_show_list", "pages_manage_posts", "pages_read_engagement", "public_profile"],
        "instagram": ["instagram_basic", "instagram_content_publish", "pages_show_list", "pages_read_engagement", "business_management"],
        "tiktok": ["user.info.basic", "video.upload", "video.publish"],
    }

    def __init__(self, config: Config, store: TokenStore = None):
        self.config = config
        self.store = store or TokenStore()
        self._states: Dict[str, Dict[str, Any]] = {}

    def _redirect_uri(self, platform: str) -> str:
        return f"{self.config.oauth_redirect_base.rstrip('/')}/oauth/{platform}/callback"

    def _make_pkce(self):
        verifier = secrets.token_urlsafe(64)[:96]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        return verifier, challenge

    def get_auth_url(self, platform: str) -> str:
        state = secrets.token_urlsafe(24)
        rec = {"platform": platform}
        redirect_uri = self._redirect_uri(platform)

        if platform == "youtube":
            if not self.config.google_client_id:
                raise ValueError("Missing GOOGLE_CLIENT_ID")
            params = {
                "client_id": self.config.google_client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": " ".join(self.SCOPES["youtube"]),
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
                "state": state,
            }
            url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)
        elif platform in ("facebook", "instagram"):
            if not self.config.meta_app_id:
                raise ValueError("Missing META_APP_ID")
            params = {
                "client_id": self.config.meta_app_id,
                "redirect_uri": redirect_uri,
                "state": state,
                "scope": ",".join(self.SCOPES[platform]),
                "response_type": "code",
            }
            url = "https://www.facebook.com/v20.0/dialog/oauth?" + urlencode(params)
        elif platform == "tiktok":
            if not self.config.tiktok_client_key:
                raise ValueError("Missing TIKTOK_CLIENT_KEY")
            verifier, challenge = self._make_pkce()
            rec["code_verifier"] = verifier
            params = {
                "client_key": self.config.tiktok_client_key,
                "response_type": "code",
                "scope": ",".join(self.SCOPES["tiktok"]),
                "redirect_uri": redirect_uri,
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
            url = "https://www.tiktok.com/v2/auth/authorize/?" + urlencode(params)
        else:
            raise ValueError(f"Unsupported platform: {platform}")

        self._states[state] = rec
        return url

    def exchange_code(self, platform: str, code: str, state: str) -> Dict[str, Any]:
        rec = self._states.pop(state, None)
        if not rec or rec.get("platform") != platform:
            raise ValueError("Invalid OAuth state")
        redirect_uri = self._redirect_uri(platform)

        if platform == "youtube":
            if not (self.config.google_client_id and self.config.google_client_secret):
                raise ValueError("Missing GOOGLE_CLIENT_ID/GOOGLE_CLIENT_SECRET")
            r = requests.post("https://oauth2.googleapis.com/token", data={
                "client_id": self.config.google_client_id,
                "client_secret": self.config.google_client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            }, timeout=30)
            r.raise_for_status()
            tok = r.json()
            tok["platform"] = "youtube"
            self.store.set("youtube", tok)
            return tok

        if platform in ("facebook", "instagram"):
            if not (self.config.meta_app_id and self.config.meta_app_secret):
                raise ValueError("Missing META_APP_ID/META_APP_SECRET")
            r = requests.get("https://graph.facebook.com/v20.0/oauth/access_token", params={
                "client_id": self.config.meta_app_id,
                "redirect_uri": redirect_uri,
                "client_secret": self.config.meta_app_secret,
                "code": code,
            }, timeout=30)
            r.raise_for_status()
            short = r.json()
            r2 = requests.get("https://graph.facebook.com/v20.0/oauth/access_token", params={
                "grant_type": "fb_exchange_token",
                "client_id": self.config.meta_app_id,
                "client_secret": self.config.meta_app_secret,
                "fb_exchange_token": short.get("access_token"),
            }, timeout=30)
            tok = r2.json() if r2.ok else short
            tok["platform"] = platform
            tok = self._attach_facebook_page(tok) if platform == "facebook" else self._attach_instagram_account(tok)
            self.store.set(platform, tok)
            return tok

        if platform == "tiktok":
            if not (self.config.tiktok_client_key and self.config.tiktok_client_secret):
                raise ValueError("Missing TIKTOK_CLIENT_KEY/TIKTOK_CLIENT_SECRET")
            data = {
                "client_key": self.config.tiktok_client_key,
                "client_secret": self.config.tiktok_client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code_verifier": rec.get("code_verifier"),
            }
            r = requests.post("https://open.tiktokapis.com/v2/oauth/token/", data=data,
                              headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30)
            r.raise_for_status()
            tok = r.json()
            tok["platform"] = "tiktok"
            self.store.set("tiktok", tok)
            return tok

        raise ValueError(f"Unsupported platform: {platform}")

    def _attach_facebook_page(self, tok: Dict[str, Any]) -> Dict[str, Any]:
        at = tok.get("access_token")
        if not at:
            return tok
        r = requests.get("https://graph.facebook.com/v20.0/me/accounts", params={"access_token": at}, timeout=30)
        if r.ok and r.json().get("data"):
            p = r.json()["data"][0]
            tok.update({"page_id": p.get("id"), "page_access_token": p.get("access_token"), "page_name": p.get("name")})
        return tok

    def _attach_instagram_account(self, tok: Dict[str, Any]) -> Dict[str, Any]:
        at = tok.get("access_token")
        if not at:
            return tok
        r = requests.get("https://graph.facebook.com/v20.0/me/accounts", params={
            "fields": "id,name,access_token,instagram_business_account",
            "access_token": at,
        }, timeout=30)
        if r.ok:
            for p in r.json().get("data", []):
                ig = p.get("instagram_business_account")
                if ig and ig.get("id"):
                    tok.update({"page_id": p.get("id"), "page_access_token": p.get("access_token"),
                                "ig_user_id": ig.get("id"), "page_name": p.get("name")})
                    break
        return tok

    def status(self) -> Dict[str, bool]:
        return {p: self.store.is_connected(p) for p in ["youtube", "facebook", "instagram", "tiktok"]}

    def disconnect(self, platform: str):
        self.store.delete(platform)
