# -*- coding: utf-8 -*-
"""
抓取配置
"""
# 国家
countries = [
    "TH",    # 泰国
    "US",    # 美国
    "ZA",    # 南非
    "MX",    # 墨西哥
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

# 固定无数据或不需要抓取的组合
skip_combinations = {
    ("TZ", "now 7-d", "froogle"),
}

# 代理配置（SOCKS5）
# proxy = {"server": "socks5://47.90.224.62:59989"}
proxy = {"server": "socks5://13.245.117.122:40000","username": "chenli","password": "8c7b9237"}


# Playwright 设置
# 浏览器身份
user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
timeout = 50_000  # 页面加载超时（毫秒）

# 账号配置
accounts = [
    {"name": "account_1", "state": "states/state1.json"},
    {"name": "account_2", "state": "states/state2.json"},
    {"name": "account_3", "state": "states/state3.json"},
    {"name": "account_4", "state": "states/state4.json"},
]
