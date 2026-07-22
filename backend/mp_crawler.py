# -*- coding: utf-8 -*-
"""微信公众平台后台评论抓取。

流程：
1. 用已登录 Cookie 请求文章页，提取 comment_id 和文章标题。
2. 用 Cookie 请求后台首页，提取 token。
3. 调 misc/appmsgcomment?action=list_comment 分页拉取精选评论。
"""
import re
import json
import time
from typing import List, Dict, Optional, Tuple
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

import httpx

from mp_login import MPLogin, USER_AGENT

COMMENT_LIST_URL = 'https://mp.weixin.qq.com/misc/appmsgcomment'


def _headers(cookie_str: str, referer: str = 'https://mp.weixin.qq.com/'):
    return {
        'Cookie': cookie_str,
        'User-Agent': USER_AGENT,
        'Referer': referer,
        'Accept': 'application/json, text/javascript, */*; q=0.01',
        'Accept-Language': 'zh-CN,zh;q=0.9',
        'X-Requested-With': 'XMLHttpRequest',
    }


def _extract_var(html: str, var_name: str) -> str:
    """从页面 HTML 中提取 var xxx = "..." 或 var xxx = '...' 或 var xxx =数字。"""
    patterns = [
        r'var\s+%s\s*=\s*["\']([^"\']+)["\']\s*;' % re.escape(var_name),
        r'var\s+%s\s*=\s*["\']?([^"\';\s]+)["\']?\s*;' % re.escape(var_name),
    ]
    for p in patterns:
        m = re.search(p, html)
        if m:
            return m.group(1).strip()
    return ''


def extract_comment_id(url: str, cookie_str: str) -> Dict:
    """请求公众号文章页，提取 comment_id、__biz、mid、idx、title。

    返回：{'comment_id':..., 'biz':..., 'mid':..., 'idx':..., 'title':..., 'url':...}
    """
    try:
        r = httpx.get(url, headers=_headers(cookie_str, referer='https://mp.weixin.qq.com/'), follow_redirects=True, timeout=20)
        r.encoding = 'utf-8'
        html = r.text
    except Exception as e:
        raise RuntimeError('请求文章页失败：%s' % e)

    # 标题
    title = ''
    m = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', html, re.S)
    if not m:
        m = re.search(r'var\s+msg_title\s*=\s*["\']([^"\']+)', html)
    if m:
        title = m.group(1).strip()

    # comment_id
    comment_id = _extract_var(html, 'comment_id')

    # 从 URL query 或 HTML 提取 __biz / mid / idx / sn
    qs = parse_qs(urlparse(str(r.url)).query)
    biz = qs.get('__biz', [''])[0]
    mid = qs.get('mid', qs.get('appmsgid', ['']))[0]
    idx = qs.get('idx', ['1'])[0]
    sn = qs.get('sn', [''])[0]

    if not biz:
        biz = _extract_var(html, 'biz') or _extract_var(html, '__biz')
    if not mid:
        mid = _extract_var(html, 'appmsgid') or _extract_var(html, 'mid')
    if idx == '1':
        idx = _extract_var(html, 'idx') or '1'
    if not sn:
        sn = _extract_var(html, 'sn')

    return {
        'title': title,
        'comment_id': comment_id,
        'biz': biz,
        'mid': mid,
        'idx': idx,
        'sn': sn,
        'url': str(r.url),
    }


def extract_token(cookie_str: str) -> str:
    """请求公众号后台首页，提取 token。"""
    try:
        r = httpx.get(
            'https://mp.weixin.qq.com/cgi-bin/home',
            headers=_headers(cookie_str),
            follow_redirects=True,
            timeout=15,
        )
        r.encoding = 'utf-8'
        text = r.text
        url = str(r.url)
    except Exception as e:
        raise RuntimeError('请求后台首页失败：%s' % e)

    # 优先从 URL 取 token
    m = re.search(r'token=([0-9]+)', url)
    if m:
        return m.group(1)
    # 从页面内容取
    m = re.search(r'token["\'\s:=]+([0-9]{6,})', text)
    if m:
        return m.group(1)
    raise RuntimeError('无法从后台首页提取 token，登录态可能已过期')


def _parse_list_comment_response(text: str) -> Optional[Dict]:
    """解析 list_comment 响应。响应可能是纯 JSON，也可能是包裹在 JS 里的 JSON。"""
    text = text.strip()
    # 1. 直接 JSON
    try:
        return json.loads(text)
    except Exception:
        pass
    # 2. 从 var xxx = {...}; 中提取
    m = re.search(r'var\s+\w+\s*=\s*(\{[\s\S]*?\})\s*;\s*$', text)
    if not m:
        m = re.search(r'(\{[\s\S]*\})', text)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    return None


def _normalize_comment(c) -> Dict:
    """把后台返回的评论字段统一成前端需要的格式。"""
    if not isinstance(c, dict):
        return {
            'content_id': '',
            'nickname': '匿名',
            'content': '',
            'like_count': 0,
            'create_time': '',
            'head_img': '',
            'is_top': False,
            'ip_location': '',
            'identity_type': 0,
            'user_comment_cnt': 0,
            'user_elected_comment_cnt': 0,
            'is_from': 0,
            'tags': {},
        }
    content = c.get('content') or c.get('comment_content') or c.get('content_content') or ''
    # 去掉 HTML 标签
    content = re.sub(r'<[^>]+>', '', content).strip()
    # 后台评论接口用 post_time / update_time，公开文章页用 create_time
    ts = c.get('post_time') or c.get('update_time') or c.get('create_time')
    tags = c.get('tag_info') or {}
    if not isinstance(tags, dict):
        tags = {}
    return {
        'content_id': str(c.get('content_id') or c.get('id') or c.get('comment_id') or ''),
        'nickname': c.get('nick_name') or c.get('nickname') or '匿名',
        'content': content,
        'like_count': int(c.get('like_num') or c.get('like_count') or 0),
        'create_time': _format_time(ts),
        'head_img': c.get('icon') or c.get('logo_url') or c.get('headimgurl') or c.get('head_img_url') or '',
        'is_top': bool(c.get('is_top')),
        'ip_location': c.get('ip_wording') or '',
        'identity_type': int(c.get('identity_type') or 0),
        'user_comment_cnt': int(c.get('user_comment_cnt') or 0),
        'user_elected_comment_cnt': int(c.get('user_elected_comment_cnt') or 0),
        'is_from': int(c.get('is_from') or 0),
        'tags': tags,
    }


def _format_time(ts):
    if not ts:
        return ''
    try:
        return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(int(ts)))
    except Exception:
        return str(ts)


def _extract_app_msg_list(html: str) -> Optional[Dict]:
    """从 list_latest_comment 页面 HTML 中提取嵌入的 app_msg_list JSON。"""
    start = html.find('var app_msg_list =')
    if start == -1:
        return None
    end = html.find('window.wx.cgiData =', start)
    if end == -1:
        end = html.find('</script>', start)
    if end == -1:
        return None
    json_str = html[start:end]
    json_str = re.sub(r'^var\s+app_msg_list\s*=\s*', '', json_str).strip().rstrip(';').strip()
    try:
        return json.loads(json_str)
    except Exception:
        return None


def fetch_comments_from_latest_page(url: str, cookie_str: str, comment_id: str = '', title: str = '', token: str = '') -> Dict:
    """请求 list_latest_comment 页面，解析其中已经嵌入的评论预览。"""
    # 用当前有效 token 替换 URL 里可能已过期的 token
    if token:
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        qs['token'] = [token]
        url = urlunparse((
            parsed.scheme, parsed.netloc, parsed.path, parsed.params,
            urlencode(qs, doseq=True), parsed.fragment
        ))
    try:
        r = httpx.get(
            url,
            headers=_headers(cookie_str, referer='https://mp.weixin.qq.com/misc/appmsgcomment'),
            follow_redirects=True,
            timeout=20,
        )
        r.encoding = 'utf-8'
        html = r.text
    except Exception as e:
        raise RuntimeError('请求留言管理页失败：%s' % e)

    data = _extract_app_msg_list(html)
    if not data:
        raise RuntimeError('无法从留言管理页解析评论数据')

    app_msg = data.get('app_msg') or []
    focus_cid = comment_id or str(data.get('focus_comment_id') or '')

    target = None
    for entry in app_msg:
        if not isinstance(entry, dict):
            continue
        item = entry.get('item') or {}
        cid = str(item.get('comment_id') or '')
        if cid and cid == focus_cid:
            target = entry
            break

    if not target and app_msg:
        # 没匹配到指定 comment_id 时，取第一个带评论的文章兜底
        for entry in app_msg:
            if isinstance(entry, dict) and entry.get('comment') and entry['comment'].get('comment'):
                target = entry
                break

    if not target:
        raise RuntimeError('未在留言管理页找到目标文章')

    item = target.get('item') or {}
    comment_data = target.get('comment') or {}
    raw_comments = comment_data.get('comment') or []
    comments = [_normalize_comment(c) for c in raw_comments if isinstance(c, dict)]

    article = {
        'title': title or item.get('title') or comment_data.get('title') or '',
        'comment_id': focus_cid or str(item.get('comment_id') or ''),
        'biz': '',
        'mid': '',
        'idx': '',
        'sn': '',
        'url': url,
    }
    return {'article': article, 'comments': comments, 'total': len(comments)}


def fetch_comments(article_url: str, cookie_str: str, token: str = '', comment_id: str = '', title: str = '', count: int = 20, max_pages: int = 100) -> Dict:
    """拉取一篇文章的评论。

    支持：
    - 公开文章页 URL：先提取 comment_id，再调后台接口。
    - 留言管理页 URL（action=list_latest_comment）：直接解析页面内嵌的评论数据。
    - 传入 comment_id：跳过公开文章页抓取。
    """
    parsed = urlparse(article_url)
    qs = parse_qs(parsed.query)
    url_action = (qs.get('action') or [''])[0]

    if not token:
        token = extract_token(cookie_str)

    # 如果用户粘贴的是留言管理页 URL，先解析页面里已经嵌好的评论（最可靠）
    latest_result = None
    if url_action == 'list_latest_comment':
        try:
            cid = comment_id or (qs.get('comment_id') or [''])[0]
            latest_result = fetch_comments_from_latest_page(article_url, cookie_str, comment_id=cid, title=title, token=token)
        except Exception:
            latest_result = None

    if comment_id:
        article = {'title': title or '', 'comment_id': comment_id, 'biz': '', 'mid': '', 'idx': '', 'sn': '', 'url': article_url}
    elif url_action == 'list_latest_comment':
        # 直接从管理页 URL 取 comment_id
        cid = (qs.get('comment_id') or [''])[0]
        article = {'title': title or '', 'comment_id': cid, 'biz': '', 'mid': '', 'idx': '', 'sn': '', 'url': article_url}
    else:
        article = extract_comment_id(article_url, cookie_str)
        if not article.get('comment_id'):
            raise RuntimeError('未在文章页中找到 comment_id，该文章可能未开启评论')

    # 管理页 HTML 里通常有标题，补一下
    if latest_result and not article.get('title'):
        article['title'] = latest_result['article'].get('title') or ''

    all_comments: List[Dict] = []
    seen = set()

    total_count = 0
    max_id = '0'

    with httpx.Client(headers=_headers(cookie_str), follow_redirects=True, timeout=20) as client:
        for page in range(max_pages):
            begin = page * count
            params = {
                'action': 'list_comment',
                'count': str(count),
                'begin': str(begin),
                'comment_id': article['comment_id'],
                'filtertype': '0',
                'day': '0',
                'type': '2',
                'max_id': str(max_id),
                'token': token,
                'lang': 'zh_CN',
                'f': 'json',
                'ajax': '1',
            }
            # 透传原 URL 里的 sendtype 等参数
            if qs.get('sendtype'):
                params['sendtype'] = qs['sendtype'][0]
            r = client.get(COMMENT_LIST_URL, params=params)
            r.encoding = 'utf-8'
            data = _parse_list_comment_response(r.text)

            if data is None:
                raise RuntimeError('评论接口返回无法解析：%s' % r.text[:200])

            # 有些返回在 base_resp 里，有些直接 ret
            base = data.get('base_resp') or {}
            ret = base.get('ret', data.get('ret', 0))
            if ret != 0:
                errmsg = base.get('errmsg') or data.get('errmsg') or ''
                raise RuntimeError('评论接口返回错误 ret=%s：%s' % (ret, errmsg))

            raw, page_total = _extract_comment_list(data)
            # 兼容旧版直接返回 comment 数组的格式
            if not raw and isinstance(data, dict):
                raw = data.get('comment') or data.get('elected_comment') or []
                if isinstance(raw, dict):
                    raw = list(raw.values())

            if page == 0:
                total_count = page_total or 0
                if raw and isinstance(raw[0], dict):
                    max_id = max((c.get('id') or 0) for c in raw if isinstance(c, dict))

            if not raw:
                break

            added = 0
            for c in raw:
                if not isinstance(c, dict):
                    continue
                n = _normalize_comment(c)
                key = n['content_id'] or (n['nickname'] + n['content'])
                if key in seen:
                    continue
                seen.add(key)
                all_comments.append(n)
                added += 1

            # 没有新增说明到底或返回重复数据
            if added == 0:
                break
            # 如果本页不足 count 条，说明已到底
            if len(raw) < count:
                break
            # 已拉够 total_count 条
            if total_count and begin + len(raw) >= total_count:
                break

            time.sleep(0.8)

    # JSON 接口没拿到数据时，回退到管理页内嵌的评论预览
    if not all_comments and latest_result and latest_result['comments']:
        return latest_result
    return {'article': article, 'comments': all_comments, 'total': len(all_comments)}


PUBLISH_LIST_URL = 'https://mp.weixin.qq.com/cgi-bin/appmsgpublish'


def _json_loads(s):
    """安全解析可能是 JSON 字符串的字段。"""
    if not s:
        return {}
    if isinstance(s, dict):
        return s
    try:
        return json.loads(s)
    except Exception:
        return {}


def _extract_comment_list(data: Optional[Dict]) -> Tuple[List, int]:
    """从 list_comment 响应中提取评论列表和总数。

    新版响应把 comment_list 包成 JSON 字符串，真正的数组在反序列化后的
    comment_list.comment 里；总数优先取 comment_list_count.total_count。
    """
    if not isinstance(data, dict):
        return [], 0
    count_info = data.get('comment_list_count') or {}
    total = count_info.get('total_count') or 0
    cl = data.get('comment_list') or {}
    if isinstance(cl, str):
        cl = _json_loads(cl)
    if isinstance(cl, dict):
        comments = cl.get('comment') or []
        if not total:
            total = cl.get('total_count') or 0
        return comments, total
    return [], total


def fetch_recent_articles(cookie_str: str, token: str = '', count: int = 20) -> List[Dict]:
    """拉取公众号后台最近已发表文章列表（用于前端选择）。

    改为直接请求留言管理页接口 list_latest_comment，该接口返回的每篇文章
    都自带 comment_id，构造出的 comment_url 可以直接用于抓取评论。

    返回：
    [ {'aid':..., 'title':..., 'link':..., 'comment_id':..., 'comment_url':..., 'create_time': 'YYYY-MM-DD HH:MM:SS'}, ... ]
    """
    if not token:
        token = extract_token(cookie_str)
    params = {
        'action': 'list_latest_comment',
        'begin': '0',
        'count': str(count),
        'sendtype': 'MASSSEND',
        'sort_type': '0',
        'token': token,
        'lang': 'zh_CN',
        'f': 'json',
        'ajax': '1',
    }
    try:
        r = httpx.get(
            COMMENT_LIST_URL,
            params=params,
            headers=_headers(cookie_str, referer='https://mp.weixin.qq.com/misc/appmsgcomment'),
            follow_redirects=True,
            timeout=20,
        )
        r.encoding = 'utf-8'
        data = _parse_list_comment_response(r.text)
    except Exception as e:
        raise RuntimeError('请求文章列表失败：%s' % e)

    if data is None:
        raise RuntimeError('文章列表接口返回无法解析：%s' % r.text[:200])

    base = data.get('base_resp') or {}
    ret = base.get('ret', data.get('ret', 0))
    if ret != 0:
        errmsg = base.get('errmsg') or data.get('errmsg') or ''
        raise RuntimeError('文章列表接口返回错误 ret=%s：%s' % (ret, errmsg))

    # list_latest_comment 把文章数组包在 JSON 字符串 app_msg_list.app_msg 里
    app_msg_list = _json_loads(data.get('app_msg_list'))
    app_msg = app_msg_list.get('app_msg') or []
    out = []
    for entry in app_msg:
        if not isinstance(entry, dict):
            continue
        item = entry.get('item') or {}
        cid = str(item.get('comment_id') or '')
        title = (item.get('title') or '').strip()
        ts = entry.get('date_time')
        comment_url = ''
        if cid and token:
            comment_url = (
                'https://mp.weixin.qq.com/misc/appmsgcomment'
                '?action=list_latest_comment&begin=0&count=10&mp_version=7'
                '&sendtype=MASSSEND&comment_id={comment_id}&token={token}&lang=zh_CN'
            ).format(comment_id=cid, token=token)
        out.append({
            'aid': str(entry.get('id') or ''),
            'title': title,
            'link': '',
            'comment_id': cid,
            'comment_url': comment_url,
            'create_time': _format_time(ts),
        })
    return out


def ensure_login() -> str:
    """确保已登录，返回 Cookie 字符串。"""
    login = MPLogin(headless=False, timeout=120)
    if not login.is_logged_in():
        login.login()
    return login.get_cookies_str()
