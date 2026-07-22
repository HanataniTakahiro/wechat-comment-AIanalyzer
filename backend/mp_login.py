# -*- coding: utf-8 -*-
"""微信公众平台后台扫码登录（同步版本，供 Flask 使用）。

借鉴 AI Image Analysis/wechat_avatar_tool/crawler/login.py 的核心逻辑，
去掉 FastAPI/CDP 依赖，直接用 playwright.sync_api 实现。
"""
import os
import json
import time
import re

from playwright.sync_api import sync_playwright

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(BASE_DIR, 'cookies', 'wechat_mp_cookies.json')
TOKEN_FILE = os.path.join(BASE_DIR, 'cookies', 'wechat_mp_token.json')

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
)


def _convert_cookies(cookies):
    """Playwright cookie 数组转 Cookie 字符串。"""
    parts = []
    for c in cookies:
        name = c.get('name')
        value = c.get('value', '')
        if name:
            parts.append('%s=%s' % (name, value))
    return '; '.join(parts)


def _extract_token(url: str, html: str) -> str:
    """从当前 URL 或页面 HTML 中提取后台 admin token（纯数字）。"""
    m = re.search(r'token=([0-9]+)', url)
    if m:
        return m.group(1)
    m = re.search(r'token["\'\s:=]+([0-9]{6,})', html)
    if m:
        return m.group(1)
    return ''


class MPLogin:
    """微信公众平台登录管理器（同步 API）"""

    MP_LOGIN_URL = 'https://mp.weixin.qq.com/'
    MP_DASHBOARD_URL = 'https://mp.weixin.qq.com/cgi-bin/home'

    def __init__(self, headless=False, timeout=120):
        self.headless = headless
        self.timeout = timeout
        self.cookies = []
        self.token = ''
        self._load_cookies()
        self._load_token()

    def _load_cookies(self):
        if os.path.exists(COOKIE_FILE):
            try:
                with open(COOKIE_FILE, 'r', encoding='utf-8') as f:
                    self.cookies = json.load(f)
            except Exception:
                self.cookies = []
        else:
            self.cookies = []

    def _save_cookies(self):
        os.makedirs(os.path.dirname(COOKIE_FILE), exist_ok=True)
        with open(COOKIE_FILE, 'w', encoding='utf-8') as f:
            json.dump(self.cookies, f, ensure_ascii=False, indent=2)

    def _load_token(self):
        self.token = ''
        if os.path.exists(TOKEN_FILE):
            try:
                with open(TOKEN_FILE, 'r', encoding='utf-8') as f:
                    self.token = (json.load(f) or {}).get('token', '')
            except Exception:
                self.token = ''

    def _save_token(self, token):
        os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
        with open(TOKEN_FILE, 'w', encoding='utf-8') as f:
            json.dump({'token': token}, f, ensure_ascii=False, indent=2)
        self.token = token

    def get_cookies_str(self):
        return _convert_cookies(self.cookies)

    def get_cookies(self):
        return self.cookies

    def get_token(self):
        return self.token

    def is_logged_in(self):
        """用已保存 Cookie + token 调真实后台接口，验证登录态是否有效。"""
        try:
            import httpx
        except Exception:
            return False
        cookie = self.get_cookies_str()
        token = self.token
        if not cookie or not token:
            return False
        try:
            r = httpx.get(
                'https://mp.weixin.qq.com/cgi-bin/appmsgpublish',
                params={
                    'sub': 'list',
                    'search_field': 'null',
                    'begin': '0',
                    'count': '1',
                    'query': '',
                    'fakeid': '',
                    'type': '101_1',
                    'free_publish_type': '1',
                    'sub_action': 'list_ex',
                    'token': token,
                    'lang': 'zh_CN',
                    'f': 'json',
                    'ajax': '1',
                },
                headers={
                    'Cookie': cookie,
                    'User-Agent': USER_AGENT,
                    'Referer': 'https://mp.weixin.qq.com/cgi-bin/home',
                },
                follow_redirects=True,
                timeout=15,
            )
            data = r.json()
            base = data.get('base_resp') or {}
            ret = base.get('ret', data.get('ret'))
            # ret == 0 表示登录态有效；如果接口返回业务错误（如参数）也先认为 token 可用
            return ret == 0
        except Exception:
            return False

    def login(self):
        """执行登录：先尝试 Cookie，失效则启动浏览器扫码。

        扫码后不会立即关闭浏览器，而是持续轮询直到真正拿到有效的 admin token，
        这样用户如果碰到协议/同意页，有充足时间手动点击确认。
        """
        if self.cookies and self.is_logged_in():
            return True

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=self.headless,
                args=['--disable-blink-features=AutomationControlled'],
            )
            context = browser.new_context(viewport={'width': 1280, 'height': 860})
            page = context.new_page()
            try:
                page.goto(self.MP_LOGIN_URL, wait_until='networkidle', timeout=30000)
                # 等待进入后台相关页面（home / message / 协议页）
                page.wait_for_url(
                    lambda url: 'cgi-bin/home' in url or 'cgi-bin/message' in url or 'readtemplate' in url,
                    timeout=self.timeout * 1000,
                )

                # 轮询直到拿到有效 token（给用户点击协议/确认的时间）
                deadline = time.time() + self.timeout
                token = ''
                while time.time() < deadline:
                    token = _extract_token(page.url, page.content())
                    if token:
                        break
                    time.sleep(1)

                if not token:
                    raise RuntimeError('未能在后台页面获取到有效 token，请确认已扫码并完成协议确认')

                self.cookies = context.cookies()
                self._save_cookies()
                self._save_token(token)
                return True
            except Exception as e:
                raise RuntimeError('登录超时或失败，请确认已扫码：%s' % e)
            finally:
                try:
                    context.close()
                except Exception:
                    pass
                try:
                    browser.close()
                except Exception:
                    pass

    def logout(self):
        """删除本地保存的登录态。"""
        self.cookies = []
        self.token = ''
        if os.path.exists(COOKIE_FILE):
            try:
                os.remove(COOKIE_FILE)
            except Exception:
                pass
        if os.path.exists(TOKEN_FILE):
            try:
                os.remove(TOKEN_FILE)
            except Exception:
                pass
