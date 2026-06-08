# -*- coding: utf-8 -*-
"""
抓取配置
"""
# 国家
countries = [
    "ZA",    # 南非
    "MX",    # 墨西哥
    "US",    # 美国
    "TH",    # 泰国
    "TZ",    # 坦桑尼亚   
]

# 时间范围
dates = [
    "now 7-d",      
    # "today 1-m",     
    # "today 3-m",
    # "today 1-y",
    # "today 5-y",
    # "2026-01-01 2026-12-31",
    # "2025-01-01 202025-12-31"
]

# 搜索类型
gprops = [
    "news",
    "web",
    "images",
    "froogle",
    "youtube",
]

# 代理配置（SOCKS5）
# proxy = {"server": "socks5://47.90.224.62:59989"}
proxy = {"server": "socks5://13.245.117.122:40000","username": "chenli","password": "8c7b9237"}


# Playwright 设置
# 浏览器身份
user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
timeout = 60_000  # 页面加载超时（毫秒）

# 账号配置
accounts = [
    {"name": "account_1", "cookies": "cookies/account_1.json"},
    # {"name": "account_2", "cookies": "cookies/account_2.json"},
    # {"name": "account_3", "cookies": "cookies/account_3.json"},
]
