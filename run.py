"""一键启动开发服务器。

    python run.py            # 默认 http://127.0.0.1:8000
    python run.py --port 9000 --host 0.0.0.0
"""

import argparse

import uvicorn

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="启动上海保租房地图服务")
    ap.add_argument("--host", default="127.0.0.1", help="监听地址（局域网访问用 0.0.0.0）")
    ap.add_argument("--port", type=int, default=8000, help="端口，默认 8000")
    ap.add_argument("--no-reload", action="store_true", help="关闭热重载")
    args = ap.parse_args()

    print(f"\n  上海保租房地图  ->  http://{args.host}:{args.port}\n")
    uvicorn.run(
        "backend.app:app",
        host=args.host,
        port=args.port,
        reload=not args.no_reload,
    )
