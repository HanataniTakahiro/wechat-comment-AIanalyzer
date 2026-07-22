# -*- coding: utf-8 -*-
"""Flask 入口：serve 前端 + 公众号后台评论抓取接口。"""
import os
import re

from flask import Flask, request, jsonify, send_file
from flask_cors import CORS

from analyzer import word_frequency
from mp_login import MPLogin
from mp_crawler import fetch_comments, fetch_recent_articles
import ai_client
import lexicon

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND = os.path.abspath(os.path.join(BASE_DIR, '..', '舆情分析工具.html'))

app = Flask(__name__)
CORS(app)

_login_manager = MPLogin(headless=False, timeout=120)

# 启动时确保词库文件存在并加载到内存
lexicon.load_lexicon()


def _extract_comment_request(data: dict):
    """从请求 JSON 中提取并校验评论抓取参数。"""
    url = (data.get('url') or '').strip()
    comment_id = (data.get('comment_id') or '').strip()
    title = (data.get('title') or '').strip()

    if not comment_id and 'mp.weixin.qq.com/misc/appmsgcomment' in url:
        m = re.search(r'[?&]comment_id=(\d+)', url)
        if m:
            comment_id = m.group(1)

    if not comment_id and not url.startswith('https://mp.weixin.qq.com/'):
        raise ValueError('请输入合法的公众号文章链接（https://mp.weixin.qq.com/...）')

    if not _login_manager.is_logged_in():
        raise PermissionError('尚未登录公众号后台，请先点击「登录公众号后台」')

    return url, comment_id, title


def _fetch_comments_for_request(data: dict):
    """根据请求参数抓取评论并返回结果。"""
    url, comment_id, title = _extract_comment_request(data)
    cookie = _login_manager.get_cookies_str()
    token = _login_manager.get_token()
    return fetch_comments(url, cookie, token=token, comment_id=comment_id, title=title)


def _get_ai_opts(data: dict):
    """从请求体提取 provider / model，未传则用 .env 默认。"""
    return data.get('provider'), data.get('model')


@app.route('/')
def index():
    return send_file(FRONTEND)


@app.route('/api/health')
def health():
    return jsonify({'ok': True})


@app.route('/api/login-status', methods=['GET'])
def api_login_status():
    """检查本地已保存的公众号后台登录态是否仍有效。"""
    debug = {'token_saved': bool(_login_manager.get_token()), 'cookie_count': len(_login_manager.get_cookies())}
    logged_in = _login_manager.is_logged_in()
    return jsonify({'logged_in': logged_in, 'debug': debug})


@app.route('/api/login', methods=['POST'])
def api_login():
    """启动浏览器扫码登录 mp.weixin.qq.com，Cookie 持久化到本地。"""
    try:
        _login_manager.login()
        return jsonify({
            'success': True,
            'logged_in': True,
            'message': '登录成功，Cookie 已保存。',
        })
    except Exception as e:
        return jsonify({'success': False, 'logged_in': False, 'message': str(e)}), 500


@app.route('/api/logout', methods=['POST'])
def api_logout():
    """清除本地保存的登录态。"""
    _login_manager.logout()
    return jsonify({'success': True, 'message': '已退出登录。'})


@app.route('/api/articles', methods=['GET'])
def api_articles():
    """返回最近群发的文章列表，供前端选择。"""
    if not _login_manager.is_logged_in():
        return jsonify({'success': False, 'message': '尚未登录公众号后台，请先点击「登录公众号后台」。'}), 401

    try:
        cookie = _login_manager.get_cookies_str()
        token = _login_manager.get_token()
        articles = fetch_recent_articles(cookie, token=token, count=20)
        return jsonify({'success': True, 'articles': articles})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/comments', methods=['POST'])
def api_comments():
    data = request.get_json(force=True, silent=True) or {}
    try:
        result = _fetch_comments_for_request(data)
        comments = result['comments']

        top_words = []
        word_error = ''
        try:
            top_words = word_frequency(comments, top_n=60)
        except Exception as e:
            word_error = str(e)

        return jsonify({
            'success': True,
            'article': result['article'],
            'comments': comments,
            'total': result['total'],
            'top_words': top_words,
            'word_error': word_error,
        })
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except PermissionError as e:
        return jsonify({'success': False, 'message': str(e)}), 401
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/ai-optimize-words', methods=['POST'])
def api_ai_optimize_words():
    """AI 分词优化。"""
    data = request.get_json(force=True, silent=True) or {}
    provider, model = _get_ai_opts(data)
    try:
        result = _fetch_comments_for_request(data)
        comments = result['comments']
        top_words = word_frequency(comments, top_n=60)
        optimized = ai_client.optimize_words(comments, top_words, top_n=30,
                                             provider=provider, model=model)
        return jsonify({
            'success': True,
            'article': result['article'],
            'top_words': top_words,
            'optimized': optimized,
        })
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except PermissionError as e:
        return jsonify({'success': False, 'message': str(e)}), 401
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/ai-analyze', methods=['POST'])
def api_ai_analyze():
    """AI 深度分析：情感、主题、建议。"""
    data = request.get_json(force=True, silent=True) or {}
    provider, model = _get_ai_opts(data)
    try:
        result = _fetch_comments_for_request(data)
        comments = result['comments']
        title = result['article'].get('title') or data.get('title') or ''
        analysis = ai_client.deep_analyze(comments, article_title=title, sample_size=100,
                                          provider=provider, model=model)
        return jsonify({
            'success': True,
            'article': result['article'],
            'analysis': analysis,
        })
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except PermissionError as e:
        return jsonify({'success': False, 'message': str(e)}), 401
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/ai-tag-comments', methods=['POST'])
def api_ai_tag_comments():
    """AI 逐条评论标注：情感 + 主题。支持分批切片。"""
    data = request.get_json(force=True, silent=True) or {}
    provider, model = _get_ai_opts(data)

    # 评论数据来源：直接从请求体拿，或从当前文章抓取
    comments = data.get('comments') or []
    if not comments:
        try:
            result = _fetch_comments_for_request(data)
            comments = result.get('comments') or []
        except (ValueError, PermissionError) as e:
            return jsonify({'success': False, 'message': str(e)}), 400
        except Exception as e:
            return jsonify({'success': False, 'message': str(e)}), 500

    if not comments:
        return jsonify({'success': False, 'message': '缺少评论数据'}), 400

    try:
        result = ai_client.tag_comments(comments, provider=provider, model=model)
        return jsonify({
            'success': True,
            'results': result['results'],
            'batches': result['batches'],
            'total': result['total'],
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


# ---------- 词库管理 ----------

@app.route('/api/lexicon', methods=['GET'])
def api_lexicon_get():
    """返回完整词库。"""
    try:
        return jsonify({'success': True, 'lexicon': lexicon.get_lexicon()})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/lexicon', methods=['POST'])
def api_lexicon_save():
    """全量保存词库。"""
    data = request.get_json(force=True, silent=True) or {}
    entries = data.get('lexicon')
    if not isinstance(entries, list):
        return jsonify({'success': False, 'message': 'lexicon 必须是数组'}), 400
    try:
        saved = lexicon.save_lexicon(entries)
        return jsonify({'success': True, 'lexicon': saved})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/lexicon/batch', methods=['POST'])
def api_lexicon_batch():
    """批量增量更新/插入词库（AI 导入用）。"""
    data = request.get_json(force=True, silent=True) or {}
    entries = data.get('entries')
    source = data.get('source', 'manual')
    if not isinstance(entries, list):
        return jsonify({'success': False, 'message': 'entries 必须是数组'}), 400
    try:
        updated = lexicon.batch_update(entries, source=source)
        return jsonify({'success': True, 'lexicon': updated})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/lexicon/delete', methods=['POST'])
def api_lexicon_delete():
    """删除指定词。"""
    data = request.get_json(force=True, silent=True) or {}
    words = data.get('words')
    if not isinstance(words, list) or not words:
        return jsonify({'success': False, 'message': 'words 必须是非空数组'}), 400
    try:
        updated = lexicon.delete_words(words)
        return jsonify({'success': True, 'lexicon': updated})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/lexicon/suggest-sentiment', methods=['POST'])
def api_lexicon_suggest_sentiment():
    """AI 推荐未标注词的情感。"""
    data = request.get_json(force=True, silent=True) or {}
    words = data.get('words')
    provider, model = _get_ai_opts(data)
    if not isinstance(words, list) or not words:
        return jsonify({'success': False, 'message': 'words 必须是非空数组'}), 400

    comments = data.get('comments') or []
    if not comments and data.get('url'):
        try:
            result = _fetch_comments_for_request(data)
            comments = result.get('comments') or []
        except Exception as e:
            return jsonify({'success': False, 'message': '抓取评论失败：%s' % e}), 500

    if not comments:
        return jsonify({'success': False, 'message': '缺少评论样本，请先分析一篇文章或传入 comments'}), 400

    try:
        suggestions = ai_client.suggest_word_sentiments(words, comments,
                                                        provider=provider, model=model)
        return jsonify({'success': True, 'suggestions': suggestions})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=False, threaded=True)
