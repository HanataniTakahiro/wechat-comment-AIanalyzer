# -*- coding: utf-8 -*-
"""加载本地 .env 配置。"""
import os

from dotenv import load_dotenv

load_dotenv()

# AI Provider: dashscope | deepseek
AI_PROVIDER = os.getenv('AI_PROVIDER', 'dashscope')

# DashScope API
DASHSCOPE_API_KEY = os.getenv('DASHSCOPE_API_KEY', '')
AI_MODEL = os.getenv('AI_MODEL', 'qwen-turbo')

# DeepSeek API
DEEPSEEK_API_KEY = os.getenv('DEEPSEEK_API_KEY', '')
DEEPSEEK_MODEL = os.getenv('DEEPSEEK_MODEL', 'deepseek-v4-pro')
DEEPSEEK_BASE_URL = os.getenv('DEEPSEEK_BASE_URL', 'https://api.deepseek.com')
