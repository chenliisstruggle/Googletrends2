"""代理服务接口封装。"""
import json
import urllib.error
import urllib.request


def fetch_proxy():
    """从代理服务获取一个新的SOCKS5代理。"""
    api_url = "https://dvapi.rebirthproxy.com/cmapi.php?rq=distribute&user=chenli&token=ZU9FaDFadGQrQWlBV3psNVEwbDV2QT09&auth=0&geo=US&city=322560&agreement=0&timeout=10&num=1&rtype=0"
   #api_url = "https://dvapi.rebirthproxy.com/cmapi.php?rq=distribute&user=chenli&token=ZU9FaDFadGQrQWlBV3psNVEwbDV2QT09&auth=0&geo=CA&city=226629&agreement=0&timeout=10&num=1&rtype=0"
    try:
        req = urllib.request.Request(
            api_url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36"
                )
            },
        )
        resp = urllib.request.urlopen(req, timeout=30)
        data = json.loads(resp.read().decode())
        if data.get("errno") == 200 and data.get("data"):
            proxy_data = data["data"]
            return {"server": f"socks5://{proxy_data['ip']}:{proxy_data['port']}"}
    except urllib.error.HTTPError as exc:
        print(f"获取代理失败: 状态码={exc.code}, 原因={exc.reason}")
    except TimeoutError as exc:
        print(f"获取代理超时: {exc}")
    except Exception as exc:
        print(f"获取代理异常: {type(exc).__name__}: {exc}")
    return None
