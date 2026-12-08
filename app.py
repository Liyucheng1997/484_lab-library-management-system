"""启动图书馆管理系统：python app.py"""
import argparse
import threading
import webbrowser

from library import DEFAULT_DB, create_app


def main():
    parser = argparse.ArgumentParser(description="图书馆管理系统")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认只允许本机访问；局域网共用时设为 0.0.0.0")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--db", default=str(DEFAULT_DB), help="数据库文件路径")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args()

    app = create_app(args.db)
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}"
    print(f"图书馆管理系统已启动：{url}\n数据库：{args.db}\n按 Ctrl+C 停止。", flush=True)
    if not args.no_browser:
        threading.Timer(0.8, webbrowser.open, args=(url,)).start()

    try:
        from waitress import serve
    except ImportError:
        app.run(host=args.host, port=args.port, threaded=True)
    else:
        serve(app, host=args.host, port=args.port, threads=8)


if __name__ == "__main__":
    main()
