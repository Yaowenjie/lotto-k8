#!/bin/bash
# 快乐8预测分析系统 - 启动脚本

cd /Users/wenyao/Projects/k8/predictor

echo "🎰 快乐8预测分析系统启动中..."

# 检查 Python
PYTHON=$(which python3 || which python)
echo "Python: $PYTHON"

# 检查依赖
python3 -c "import flask, flask_cors, sqlite3" 2>/dev/null && echo "✅ Flask + sqlite3 OK" || echo "❌ 需要安装依赖"

# 启动 API 服务 (后台)
echo "启动 API 服务 (端口 5177)..."
python3 api_server.py &
API_PID=$!
sleep 2

# 检查 API
curl -s http://localhost:5177/api/ping > /dev/null 2>&1
if [ $? -eq 0 ]; then
    echo "✅ API 服务已就绪"
else
    echo "❌ API 服务启动失败"
fi

echo ""
echo "========================================="
echo "🎯 打开浏览器访问:"
echo ""
echo "  📊 Dashboard (推荐 - 完整可视化):"
echo "    file://$(pwd)/templates/dashboard.html"
echo ""
echo "  🌐 或配置浏览器代理到 API:"
echo "    http://localhost:5177"
echo ""
echo "  📱 Streamlit 应用 (需配置):"
echo "    streamlit run app.py"
echo ""
echo "========================================="
echo "进程 PID: $API_PID"
echo "停止服务: kill $API_PID"
echo ""
