#!/bin/sh
set -eu

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$project_dir"

help() {
  printf '%s\n' \
    '用法: ./docker.sh {start|build|restart|stop|down|status|logs|help}' \
    '  start   启动服务' \
    '  build   构建并启动服务' \
    '  restart 移除容器后重新构建并启动' \
    '  stop    停止服务' \
    '  down    停止并移除容器' \
    '  status  查看服务状态' \
    '  logs    查看实时日志' \
    '  help    显示帮助'
}

case "${1:-}" in
  start) shift; exec docker compose up -d "$@" ;;
  build) shift; exec docker compose up -d --build "$@" ;;
  restart)
    shift
    docker compose down
    exec docker compose up -d --build "$@"
    ;;
  stop) shift; exec docker compose stop "$@" ;;
  down) shift; exec docker compose down "$@" ;;
  status) shift; exec docker compose ps "$@" ;;
  logs) shift; exec docker compose logs -f "$@" ;;
  help|-h|--help|'') help ;;
  *)
    help >&2
    exit 2
    ;;
esac
