"""代理管理"""
import urllib.request
import json

def fetch_proxy():
    """从代理服务获取一个新的 SOCKS5 代理"""
    api_url = "https://dvapi.rebirthproxy.com/cmapi.php?rq=distribute&user=VectorEcho&token=WTdnWkhDbEVaY2JGS3ZGZ0FpNFc0UT09&auth=0&geo=US&city=all&agreement=0&timeout=8&num=1&rtype=0"
    try:
        req = urllib.request.Request(api_url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })
        resp = urllib.request.urlopen(req, timeout=30)
        data = json.loads(resp.read().decode())
        if data.get("errno") == 200 and data.get("data"):
            ip = data["data"]["ip"]
            port = data["data"]["port"]
            # print({"server": f"socks5://{ip}:{port}"})
            return {"server": f"socks5://{ip}:{port}"}
    except urllib.error.HTTPError as e:
        print(f"获取代理失败:状态码={e.code}, 原因={e.reason}")
    except TimeoutError as e:
        print(f"获取代理超时:{e}")
    except Exception as e:
        print(f"获取代理异常:{type(e).__name__}:{e}")
    return None

# fetch_proxy()
