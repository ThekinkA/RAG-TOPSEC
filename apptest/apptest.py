import sys
import sqlite3
import traceback
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QLineEdit, QTableWidget, QTableWidgetItem,
    QSizePolicy, QHeaderView, QMessageBox, QComboBox, QScrollArea,
    QFrame, QTextEdit, QDialog, QGraphicsDropShadowEffect, QListWidget,
    QListWidgetItem
)
from PyQt5.QtCore import Qt, QTimer, QThread, pyqtSignal, QPropertyAnimation, QEasingCurve, QRect, QUrl
from PyQt5.QtGui import QFont, QColor, QPalette, QIntValidator, QPainter, QPen, QDesktopServices
import os
import re
import json
import requests
from urllib.parse import quote


class ChatWorker(QThread):
    """处理聊天请求的工作线程"""
    message_received = pyqtSignal(str)
    sources_received = pyqtSignal(list)
    error_occurred = pyqtSignal(str)
    finished_signal = pyqtSignal()

    def __init__(self, messages):
        super().__init__()
        self.messages = messages
        self.abort_flag = False

    def run(self):
        try:
            url = "http://127.0.0.1:16361/chat"
            payload = {"messages": self.messages}
            
            response = requests.post(url, json=payload, stream=True, timeout=30)
            
            if not response.ok:
                self.error_occurred.emit(f"HTTP 错误! 状态: {response.status_code}")
                return

            sources = []
            full_response = ""
            
            for line in response.iter_lines(decode_unicode=True):
                if self.abort_flag:
                    break
                    
                if line and line.startswith("data: "):
                    try:
                        data = json.loads(line[6:])
                        if data.get("type") == "sources":
                            sources = data.get("sources", [])
                            self.sources_received.emit(sources)
                        elif data.get("type") == "content":
                            content = data.get("choices", [{}])[0].get("delta", {}).get("content", "")
                            if content:
                                full_response += content
                                self.message_received.emit(content)
                        elif data.get("type") == "error":
                            error_msg = data.get("error", {}).get("message", "发生未知错误")
                            self.error_occurred.emit(error_msg)
                            return
                        elif data.get("type") == "done":
                            break
                    except json.JSONDecodeError:
                        continue
                        
        except requests.exceptions.RequestException as e:
            self.error_occurred.emit(f"网络连接失败: {str(e)}. 请检查后端服务是否正在运行。")
        except Exception as e:
            self.error_occurred.emit(f"发生错误: {str(e)}")
        finally:
            self.finished_signal.emit()

    def abort(self):
        self.abort_flag = True


class ChatMessage(QWidget):
    """聊天消息组件"""
    def __init__(self, role, content, sources=None, is_error=False):
        super().__init__()
        self.role = role
        self.content = content
        self.sources = sources or []
        self.is_error = is_error
        self.sources_visible = False
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # 消息容器
        message_widget = QWidget()
        if self.role == "user":
            message_widget.setStyleSheet("""
                QWidget {
                    background-color: #e9efff;
                    border-radius: 8px;
                    padding: 12px;
                }
            """)
        elif self.is_error:
            message_widget.setStyleSheet("""
                QWidget {
                    background-color: #fff2f2;
                    border: 1px solid #ffcccc;
                    border-radius: 8px;
                    padding: 12px;
                }
            """)
        else:
            message_widget.setStyleSheet("""
                QWidget {
                    background-color: #f7f7fb;
                    border-radius: 8px;
                    padding: 12px;
                }
            """)

        message_layout = QVBoxLayout(message_widget)
        message_layout.setContentsMargins(0, 0, 0, 0)

        # 角色和内容
        content_layout = QHBoxLayout()
        
        role_label = QLabel("我：" if self.role == "user" else "小信：")
        role_label.setStyleSheet(f"""
            QLabel {{
                font-weight: bold;
                color: {'#3a86ff' if self.role == 'user' else ('#d8000c' if self.is_error else '#22223b')};
            }}
        """)
        content_layout.addWidget(role_label)

        # 调用静态的 render_markdown 方法
        content_label = QLabel(ChatMessage.render_markdown(self.content))
        content_label.setWordWrap(True)
        content_label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextBrowserInteraction)
        content_label.setOpenExternalLinks(True)
        content_layout.addWidget(content_label, 1)

        message_layout.addLayout(content_layout)
        layout.addWidget(message_widget)

        # 引用来源
        if self.sources and self.role == "assistant":
            sources_container = QWidget()
            sources_layout = QVBoxLayout(sources_container)
            sources_layout.setContentsMargins(0, 10, 0, 0)

            # 切换按钮
            self.toggle_btn = QPushButton("展开引用来源 ›")
            self.toggle_btn.setStyleSheet("""
                QPushButton {
                    background: none;
                    border: none;
                    color: #555;
                    font-size: 13px;
                    font-weight: bold;
                    text-align: left;
                    padding: 2px 4px;
                }
                QPushButton:hover {
                    color: #3a86ff;
                }
            """)
            self.toggle_btn.clicked.connect(self.toggle_sources)
            sources_layout.addWidget(self.toggle_btn)

            # 来源列表
            self.sources_widget = QWidget()
            sources_list_layout = QVBoxLayout(self.sources_widget)
            sources_list_layout.setContentsMargins(0, 8, 0, 0)

            for source in self.sources:
                source_btn = QPushButton(f"📄 {source.get('filename', '未知文件')}")
                source_btn.setStyleSheet("""
                    QPushButton {
                        color: #3a86ff;
                        text-decoration: none;
                        font-size: 13px;
                        background: none;
                        border: none;
                        text-align: left;
                        padding: 2px 6px;
                        border-radius: 4px;
                    }
                    QPushButton:hover {
                        background-color: #e9efff;
                        text-decoration: underline;
                    }
                """)
                source_btn.clicked.connect(lambda checked, f=source.get('filename'): self.open_download(f))
                sources_list_layout.addWidget(source_btn)

            self.sources_widget.hide()
            sources_layout.addWidget(self.sources_widget)
            layout.addWidget(sources_container)

    def toggle_sources(self):
        self.sources_visible = not self.sources_visible
        if self.sources_visible:
            self.sources_widget.show()
            self.toggle_btn.setText("收起引用来源 ⌄")
        else:
            self.sources_widget.hide()
            self.toggle_btn.setText("展开引用来源 ›")

    def open_download(self, filename):
        if filename:
            url = f"http://127.0.0.1:16361/download?filename={quote(filename)}"
            QDesktopServices.openUrl(QUrl(url))

    @staticmethod
    def render_markdown(text):
        """
        次要修复：将 Markdown 渲染功能设为静态方法，以供其他类调用，避免代码重复。
        """
        if not text:
            return ''
        # 转义HTML字符
        html = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        html = html.replace('"', '&quot;').replace("'", '&#39;')
        
        # 渲染markdown
        html = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', html)
        html = re.sub(r'__(.*?)__', r'<strong>\1</strong>', html)
        html = re.sub(r'\*(.*?)\*', r'<em>\1</em>', html)
        html = re.sub(r'_(.*?)_', r'<em>\1</em>', html)
        html = re.sub(r'`([^`]+)`', r'<code>\1</code>', html)
        html = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2" target="_blank">\1</a>', html)
        html = html.replace('\n', '<br>')
        
        return html


class ChatCopilotSidebar(QWidget):
    """聊天助手侧边栏"""
    def __init__(self, parent=None):
        super().__init__(parent)
        
        self.chat_history = []
        self.streaming = False
        self.current_worker = None
        self.stream_content = ""
        self.current_sources = []
        self.visible = False
        
        self.init_ui()
        self.init_animation()
        
    def init_ui(self):
        # 设置固定尺寸和位置
        self.setFixedSize(380, self.parent().height())
        self.move(self.parent().width(), 0)  # 初始位置在屏幕右侧外
        
        # 设置样式
        self.setStyleSheet("""
            QWidget {
                background: white;
                border-left: 2px solid rgba(34,34,59,0.12);
            }
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 头部
        header = QWidget()
        header.setFixedHeight(56)
        header.setStyleSheet("background: #f7f7fb; border-bottom: 1px solid #eee;")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 0, 20, 0)

        title_label = QLabel("天融信 AI 助手 · 小信")
        title_label.setStyleSheet("font-weight: bold; font-size: 18px;")
        header_layout.addWidget(title_label)

        header_layout.addStretch()

        # 重置按钮
        reset_btn = QPushButton("🔄")
        reset_btn.setFixedSize(30, 30)
        reset_btn.setToolTip("重置聊天记录")
        reset_btn.setStyleSheet("""
            QPushButton {
                background: none;
                border: none;
                font-size: 16px;
                color: #888;
                border-radius: 15px;
            }
            QPushButton:hover {
                color: #3a86ff;
                background: #f0f8ff;
            }
        """)
        reset_btn.clicked.connect(self.reset_chat)
        header_layout.addWidget(reset_btn)

        close_btn = QPushButton("×")
        close_btn.setFixedSize(30, 30)
        close_btn.setStyleSheet("""
            QPushButton {
                background: none;
                border: none;
                font-size: 28px;
                color: #888;
            }
            QPushButton:hover {
                color: #333;
            }
        """)
        close_btn.clicked.connect(self.hide_sidebar)
        header_layout.addWidget(close_btn)

        layout.addWidget(header)

        # 消息区域
        self.messages_area = QScrollArea()
        self.messages_area.setWidgetResizable(True)
        self.messages_area.setStyleSheet("background: #fdfdfd; border: none;")
        
        self.messages_widget = QWidget()
        self.messages_layout = QVBoxLayout(self.messages_widget)
        self.messages_layout.setContentsMargins(18, 18, 18, 18)
        self.messages_layout.setSpacing(16)
        self.messages_layout.addStretch()

        self.messages_area.setWidget(self.messages_widget)
        layout.addWidget(self.messages_area)

        # 欢迎消息
        self.show_welcome_message()

        # 输入区域
        input_area = QWidget()
        input_area.setFixedHeight(64)
        input_area.setStyleSheet("background: #fff; border-top: 1px solid #eee;")
        input_layout = QHBoxLayout(input_area)
        input_layout.setContentsMargins(16, 12, 16, 12)

        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("问问小信…")
        self.input_edit.setAttribute(Qt.WA_InputMethodEnabled, True)  # 启用输入法支持
        self.input_edit.setStyleSheet("""
            QLineEdit {
                height: 40px;
                border: 1px solid #ddd;
                border-radius: 20px;
                padding: 0 16px;
                font-size: 15px;
                background: #f7f7fb;
            }
            QLineEdit:focus {
                border-color: #3a86ff;
            }
        """)
        self.input_edit.returnPressed.connect(self.send_message)
        input_layout.addWidget(self.input_edit)

        self.send_btn = QPushButton("发送")
        self.send_btn.setFixedSize(80, 40)
        self.send_btn.setStyleSheet("""
            QPushButton {
                background: #3a86ff;
                color: white;
                border: none;
                border-radius: 20px;
                font-size: 15px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: #2a76ef;
            }
            QPushButton:disabled {
                background: #b3c7f7;
            }
        """)
        self.send_btn.clicked.connect(self.send_message)
        input_layout.addWidget(self.send_btn)

        layout.addWidget(input_area)

    def init_animation(self):
        """初始化滑动动画"""
        self.slide_animation = QPropertyAnimation(self, b"pos")
        self.slide_animation.setDuration(300)
        self.slide_animation.setEasingCurve(QEasingCurve.OutCubic)

    def show_sidebar(self):
        """显示侧边栏"""
        if self.visible:
            return
            
        self.visible = True
        self.show()
        self.raise_()
        
        # --- 主要 Bug 修复 ---
        # 在播放“显示”动画前，必须断开之前 hide_sidebar 操作时连接的 finished 信号。
        # 否则，当“显示”动画结束时，会错误地触发 self.hide()，导致侧边栏闪退。
        try:
            self.slide_animation.finished.disconnect()
        except TypeError:
            # 如果之前没有连接任何信号，disconnect会抛出TypeError，属正常情况，可忽略。
            pass

        # 动画滑入
        start_pos = QRect(self.parent().width(), 0, 380, self.parent().height())
        end_pos = QRect(self.parent().width() - 380, 0, 380, self.parent().height())
        
        self.slide_animation.setStartValue(start_pos.topLeft())
        self.slide_animation.setEndValue(end_pos.topLeft())
        self.slide_animation.start()

    def hide_sidebar(self):
        """隐藏侧边栏"""
        if not self.visible:
            return
            
        self.visible = False
        
        # 动画滑出
        start_pos = QRect(self.parent().width() - 380, 0, 380, self.parent().height())
        end_pos = QRect(self.parent().width(), 0, 380, self.parent().height())
        
        self.slide_animation.setStartValue(start_pos.topLeft())
        self.slide_animation.setEndValue(end_pos.topLeft())

        # 断开之前的连接，避免重复连接
        try:
            self.slide_animation.finished.disconnect()
        except TypeError:
            pass
        # 仅在本次“隐藏”动画结束时，才真正地隐藏组件
        self.slide_animation.finished.connect(self.hide)
        self.slide_animation.start()

    def update_size(self):
        """更新侧边栏尺寸"""
        self.setFixedHeight(self.parent().height())
        if self.visible:
            self.move(self.parent().width() - 380, 0)
        else:
            self.move(self.parent().width(), 0)

    def show_welcome_message(self):
        if not self.chat_history and not self.streaming:
            welcome_widget = QWidget()
            welcome_layout = QVBoxLayout(welcome_widget)
            welcome_layout.setContentsMargins(20, 50, 20, 50)

            # 欢迎logo
            logo_label = QLabel("信")
            logo_label.setAlignment(Qt.AlignCenter)
            logo_label.setFixedSize(60, 60)
            logo_label.setStyleSheet("""
                QLabel {
                    background: #22223b;
                    color: white;
                    font-size: 28px;
                    font-weight: bold;
                    border-radius: 30px;
                }
            """)
            welcome_layout.addWidget(logo_label, 0, Qt.AlignCenter)

            # 欢迎文本
            welcome_text = QLabel("你好，我是小信，天融信的 AI 助手。")
            welcome_text.setAlignment(Qt.AlignCenter)
            welcome_text.setStyleSheet("color: #555; font-size: 16px; margin: 20px 0 10px 0;")
            welcome_layout.addWidget(welcome_text)

            suggestion_text = QLabel("可以向我提问网络安全基础知识和产品文档等问题哦 ~")
            suggestion_text.setAlignment(Qt.AlignCenter)
            suggestion_text.setStyleSheet("color: #777; font-size: 14px;")
            welcome_layout.addWidget(suggestion_text)

            self.messages_layout.insertWidget(self.messages_layout.count() - 1, welcome_widget)

    def hide_welcome_message(self):
        # 移除欢迎消息
        while self.messages_layout.count() > 1:
            item = self.messages_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def send_message(self):
        if self.streaming or not self.input_edit.text().strip():
            return

        user_input = self.input_edit.text().strip()
        self.input_edit.clear()

        # 隐藏欢迎消息
        if not self.chat_history:
            self.hide_welcome_message()

        # 添加用户消息
        user_message = {"role": "user", "content": user_input}
        self.chat_history.append(user_message)
        self.add_message_widget("user", user_input)

        # 开始流式响应
        self.streaming = True
        self.stream_content = ""
        self.current_sources = []
        self.send_btn.setEnabled(False)
        self.input_edit.setEnabled(False)

        # 添加流式消息占位符
        self.streaming_widget = QWidget()
        streaming_layout = QVBoxLayout(self.streaming_widget)
        streaming_layout.setContentsMargins(12, 12, 12, 12)

        streaming_message = QWidget()
        streaming_message.setStyleSheet("""
            QWidget {
                background-color: #f7f7fb;
                border-radius: 8px;
                padding: 12px;
            }
        """)
        streaming_msg_layout = QHBoxLayout(streaming_message)
        streaming_msg_layout.setContentsMargins(0, 0, 0, 0)

        role_label = QLabel("小信：")
        role_label.setStyleSheet("font-weight: bold; color: #22223b;")
        streaming_msg_layout.addWidget(role_label)

        self.streaming_label = QLabel("")
        self.streaming_label.setWordWrap(True)
        streaming_msg_layout.addWidget(self.streaming_label, 1)

        # 添加闪烁光标
        cursor_label = QLabel("▋")
        cursor_label.setStyleSheet("color: #3a86ff;")
        streaming_msg_layout.addWidget(cursor_label)

        # 光标闪烁动画
        self.cursor_timer = QTimer()
        self.cursor_timer.timeout.connect(lambda: cursor_label.setVisible(not cursor_label.isVisible()))
        self.cursor_timer.start(500)

        streaming_layout.addWidget(streaming_message)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, self.streaming_widget)
        self.scroll_to_bottom()

        # 启动工作线程
        messages_to_send = [msg for msg in self.chat_history if not msg.get('isError')]
        self.current_worker = ChatWorker(messages_to_send)
        self.current_worker.message_received.connect(self.on_message_received)
        self.current_worker.sources_received.connect(self.on_sources_received)
        self.current_worker.error_occurred.connect(self.on_error_occurred)
        self.current_worker.finished_signal.connect(self.on_chat_finished)
        self.current_worker.start()

    def on_message_received(self, content):
        self.stream_content += content
        # 渲染markdown并更新显示
        rendered_content = ChatMessage.render_markdown(self.stream_content)
        self.streaming_label.setText(rendered_content)
        self.scroll_to_bottom()

    def on_sources_received(self, sources):
        self.current_sources = sources

    def on_error_occurred(self, error_msg):
        # 移除流式占位符
        if hasattr(self, 'streaming_widget'):
            self.streaming_widget.deleteLater()
            if hasattr(self, 'cursor_timer'):
                self.cursor_timer.stop()

        # 添加错误消息
        error_message = {"role": "assistant", "content": error_msg, "isError": True}
        self.chat_history.append(error_message)
        self.add_message_widget("assistant", error_msg, is_error=True)

    def on_chat_finished(self):
        self.streaming = False
        self.send_btn.setEnabled(True)
        self.input_edit.setEnabled(True)

        # 移除流式占位符
        if hasattr(self, 'streaming_widget'):
            self.streaming_widget.deleteLater()
            if hasattr(self, 'cursor_timer'):
                self.cursor_timer.stop()

        # 添加完整的助手消息
        if self.stream_content:
            assistant_message = {
                "role": "assistant", 
                "content": self.stream_content, 
                "sources": self.current_sources
            }
            self.chat_history.append(assistant_message)
            self.add_message_widget("assistant", self.stream_content, self.current_sources)

        self.current_worker = None

    def add_message_widget(self, role, content, sources=None, is_error=False):
        message_widget = ChatMessage(role, content, sources, is_error)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, message_widget)
        self.scroll_to_bottom()

    def scroll_to_bottom(self):
        QTimer.singleShot(10, lambda: self.messages_area.verticalScrollBar().setValue(
            self.messages_area.verticalScrollBar().maximum()))

    def reset_chat(self):
        """重置聊天记录"""
        # 停止当前的聊天工作线程
        if self.current_worker and self.current_worker.isRunning():
            self.current_worker.abort()
            self.current_worker.wait(1000)  # 等待最多1秒
        
        # 清空聊天历史
        self.chat_history = []
        self.streaming = False
        self.stream_content = ""
        self.current_sources = []
        
        # 重置UI状态
        self.send_btn.setEnabled(True)
        self.input_edit.setEnabled(True)
        self.input_edit.clear()
        
        # 清空消息显示区域
        while self.messages_layout.count() > 1:
            item = self.messages_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        
        # 显示欢迎消息
        self.show_welcome_message()

    def closeEvent(self, event):
        # 停止当前的聊天工作线程
        if self.current_worker and self.current_worker.isRunning():
            self.current_worker.abort()
            self.current_worker.wait(1000)  # 等待最多1秒
        super().closeEvent(event)


class SensitiveFileWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SensWatch")
        self.setGeometry(100, 100, 900, 600)
        
        # 分页相关变量
        self.current_page = 1
        self.page_size = 18
        self.total_records = 0
        self.total_pages = 0
        
        # 搜索状态变量
        self.current_search_text = ""
        self.current_filter_type = "文件名"
        
        # 连接数据库
        script_dir = os.path.dirname(os.path.abspath(__file__))
        self.db_path = os.path.join(script_dir, "output.db")
        self.conn = sqlite3.connect(self.db_path)
        self.cursor = self.conn.cursor()
        
        # 存储文件路径的字典 - 使用行索引作为键
        self.file_paths = {}
        
        # 创建新列（如果不存在）
        try:
            self.cursor.execute("""
                ALTER TABLE detection_results 
                ADD COLUMN rule_numbers TEXT;
            """)
            self.cursor.execute("""
                ALTER TABLE detection_results 
                ADD COLUMN total_sensitive_count INTEGER;
            """)
            self.conn.commit()
        except sqlite3.Error:
            # 如果列已存在，忽略错误
            pass
        
        # ---------- 主容器 ----------
        main_widget = QWidget()
        main_layout = QVBoxLayout(main_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ---------- 顶部导航 ----------
        nav = QWidget()
        nav.setStyleSheet("background:#6ea6e6;")
        nav_layout = QHBoxLayout(nav)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(0)

        title = QLabel("SensWatch")
        title.setFont(QFont("Microsoft YaHei", 28, QFont.Bold))
        title.setStyleSheet("color:white;")
        nav_layout.addStretch(1)
        nav_layout.addWidget(title, alignment=Qt.AlignCenter)
        nav_layout.addStretch(1)
        main_layout.addWidget(nav)

        # ---------- 搜索框 ----------
        search_container = QWidget()
        s_layout = QHBoxLayout(search_container)
        s_layout.setContentsMargins(200, 60, 200, 40)
        s_layout.addStretch(1)

        search_box = QWidget()
        search_box.setFixedWidth(860)
        sb_layout = QHBoxLayout(search_box)
        sb_layout.setContentsMargins(0, 0, 0, 0)
        sb_layout.setSpacing(8)

        # 添加筛选下拉框
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["文件名", "规则编号", "最小敏感信息数"])
        self.filter_combo.setFixedSize(120, 40)
        self.filter_combo.setStyleSheet("""
            QComboBox {
                font-size: 16px;
                border: 1.5px solid #d0e3f5;
                border-radius: 8px;
                padding: 0 8px;
                background: white;
                color: #333333;
            }
            QComboBox::drop-down {
                border: none;
                width: 20px;
            }
            QComboBox::down-arrow {
                image: url(down_arrow.png);
                width: 12px;
                height: 12px;
            }
            QComboBox QAbstractItemView {
                border: 1.5px solid #d0e3f5;
                border-radius: 8px;
                background: white;
                selection-background-color: #f0f8ff;
                selection-color: #333333;
            }
        """)
        self.filter_combo.currentIndexChanged.connect(self.update_search_placeholder)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("输入文件名进行搜索")
        self.search_edit.setFixedHeight(40)
        self.search_edit.setStyleSheet("""
            QLineEdit {
                font-size:20px;
                border:1.5px solid #d0e3f5;
                border-radius:8px;
                padding-left:12px;
                background:white;
                color: black;
            }
        """)
        self.search_edit.returnPressed.connect(self.search_files)

        search_btn = QPushButton("🔍")
        search_btn.setFixedSize(40, 40)
        search_btn.setStyleSheet("""
            QPushButton {
                background:white;
                font-size:20px;
                border:1.5px solid #d0e3f5;
                border-radius:8px;
            }
            QPushButton:hover {
                background:#f0f8ff;
            }
        """)
        search_btn.clicked.connect(self.search_files)

        sb_layout.addWidget(self.search_edit)
        sb_layout.addWidget(self.filter_combo)
        sb_layout.addWidget(search_btn)
        s_layout.addWidget(search_box)
        s_layout.addStretch(1)
        main_layout.addWidget(search_container)

        # ---------- 表格 ----------
        table_area = QWidget()
        t_area_layout = QHBoxLayout(table_area)
        t_area_layout.setContentsMargins(200, 0, 200, 10)
        t_area_layout.setSpacing(0)

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels([
            "序号", "文件名", "敏感信息数", "MD5码", "规则编号", "发现时间"
        ])
        
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        # 设置序号列宽度为总宽度的1/4，其余自适应
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 80)  # 先设置一个较小的宽度
        # 其余列自适应
        for col in range(1, 6):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setShowGrid(False)

        self.table.setStyleSheet("""
            QTableWidget {
                font-size:20px;
                border:none;
                border-radius:8px;
                background:#f0f8ff;
            }
            QTableWidget::item {
                border-bottom:1px solid #6ea6e6;
            }
            QHeaderView::section {
                background:#dbe7f8;
                font-weight:bold;
                font-size:20px;
                height:48px;
                border:none;
            }
            QTableWidget, QTableWidget::item {
                color: #333333;
            }
        """)

        t_area_layout.addWidget(self.table)
        main_layout.addWidget(table_area)

        # ---------- 分页导航栏 ----------
        pagination = QWidget()
        pagination.setFixedHeight(50)
        pagination_layout = QHBoxLayout(pagination)
        pagination_layout.setContentsMargins(200, 0, 200, 10)
        pagination_layout.setSpacing(20)

        # 上一页按钮
        self.prev_btn = QPushButton("上一页")
        self.prev_btn.setFixedSize(100, 40)
        self.prev_btn.setStyleSheet("""
            QPushButton {
                background: white;
                border: 1.5px solid #6ea6e6;
                border-radius: 8px;
                font-size: 16px;
                color: #333333;
            }
            QPushButton:hover {
                background: #f0f8ff;
            }
            QPushButton:disabled {
                background: #f5f5f5;
                border-color: #cccccc;
                color: #999999;
            }
        """)
        self.prev_btn.clicked.connect(self.prev_page)
        pagination_layout.addWidget(self.prev_btn)

        # 页码显示
        self.page_label = QLabel()
        self.page_label.setStyleSheet("""
            QLabel {
                font-size: 16px;
                color: #333333;
            }
        """)
        pagination_layout.addWidget(self.page_label)

        # 页码输入框
        self.page_input = QLineEdit()
        self.page_input.setFixedSize(60, 40)
        self.page_input.setValidator(QIntValidator(1, 999999))
        self.page_input.setStyleSheet("""
            QLineEdit {
                font-size: 16px;
                border: 1.5px solid #6ea6e6;
                border-radius: 8px;
                padding: 0 5px;
                background: white;
                color: #333333;
            }
        """)
        self.page_input.returnPressed.connect(self.jump_to_page)
        pagination_layout.addWidget(self.page_input)

        # 下一页按钮
        self.next_btn = QPushButton("下一页")
        self.next_btn.setFixedSize(100, 40)
        self.next_btn.setStyleSheet(self.prev_btn.styleSheet())
        self.next_btn.clicked.connect(self.next_page)
        pagination_layout.addWidget(self.next_btn)

        pagination_layout.addStretch()
        main_layout.addWidget(pagination)


        self.setCentralWidget(main_widget)

        # ---------- 聊天助手按钮 ----------
        # 创建右下角的聊天助手按钮，模仿Vue组件的圆形按钮设计
        self.chat_btn = QPushButton("信", self)
        self.chat_btn.setToolTip("天融信 AI 助手 · 小信")
        self.chat_btn.setFixedSize(56, 56)
        self.chat_btn.setStyleSheet("""
            QPushButton {
                background: #22223b;
                color: white;
                border: none;
                border-radius: 28px;
                font-size: 14px;
                font-weight: bold;
                font-family: Arial, sans-serif;
            }
            QPushButton:hover {
                background: #333355;
                box-shadow: 0 4px 16px rgba(34,34,59,0.3);
            }
        """)
        self.chat_btn.clicked.connect(self.open_chat_copilot)
        self.chat_btn.raise_()  # 保证按钮悬浮在最上层
        # 初始放在右下角，后续resizeEvent会自动调整
        self.chat_btn.move(self.width() - 88, self.height() - 88)
        self.chat_btn.show()
        self.chat_btn.setParent(self)

        # 聊天助手侧边栏实例
        self.chat_sidebar = None

        # 创建定时器用于定期刷新数据
        self.refresh_timer = QTimer()
        self.refresh_timer.timeout.connect(self.refresh_table_data)
        self.refresh_timer.start(3000)  # 3s刷新

        # 初始化数据
        self.calculate_total_records()
        self.load_table_data()
        
    def get_rule_search_result(self, page=None):
        """
        次要修复: 移除了未被使用的 silent 参数。
        返回规则编号搜索的总数和当前页数据。
        """
        rule_numbers = []
        for num_str in self.current_search_text.split('、'):
            num = num_str.strip()
            if not num.isdigit():
                return 0, []
            rule_numbers.append(num)
        if not rule_numbers:
            return 0, []
        # 查询所有有规则编号的行
        data_query = """
            SELECT file_name, total_sensitive_count, md5, rule_numbers, detect_time, file_path 
            FROM detection_results
            WHERE rule_numbers IS NOT NULL AND rule_numbers != ''
        """
        self.cursor.execute(data_query)
        all_rows = self.cursor.fetchall()
        # 过滤：只有当用户输入编号集合是文件规则编号集合的子集时才保留
        input_set = set(rule_numbers)
        filtered_rows = []
        for row in all_rows:
            file_rule_set = set([x.strip() for x in str(row[3]).split('、') if x.strip()])
            if input_set.issubset(file_rule_set):
                filtered_rows.append(row)
        total = len(filtered_rows)
        if page is not None:
            start = (page - 1) * self.page_size
            end = min(start + self.page_size, total)
            page_rows = filtered_rows[start:end]
        else:
            page_rows = filtered_rows
        return total, page_rows

    def calculate_total_records(self):
        """计算总记录数"""
        try:
            if self.current_search_text:
                if self.current_filter_type == "规则编号":
                    try:
                        total, _ = self.get_rule_search_result()
                        self.total_records = total
                        self.total_pages = max(1, (self.total_records + self.page_size - 1) // self.page_size)
                    except ValueError as e:
                        QMessageBox.warning(self, "输入错误", f"{str(e)}")
                        self.total_records = 0
                        self.total_pages = 0
                else:
                    conditions = []
                    params = []
                    if self.current_filter_type == "文件名":
                        conditions.append("file_name LIKE ?")
                        params.append(f"%{self.current_search_text}%")
                    else:  # 最小敏感信息数
                        try:
                            min_count = int(self.current_search_text)
                            conditions.append("total_sensitive_count >= ?")
                            params.append(min_count)
                        except ValueError:
                            self.total_records = 0
                            self.total_pages = 0
                            return
                    count_query = f"SELECT COUNT(*) FROM detection_results WHERE {' AND '.join(conditions)}"
                    self.cursor.execute(count_query, params)
                    self.total_records = self.cursor.fetchone()[0]
                    self.total_pages = (self.total_records + self.page_size - 1) // self.page_size
            else:
                self.cursor.execute("SELECT COUNT(*) FROM detection_results")
                self.total_records = self.cursor.fetchone()[0]
                self.total_pages = (self.total_records + self.page_size - 1) // self.page_size
        except sqlite3.Error as e:
            QMessageBox.warning(self, "错误", f"计算总记录数时发生错误：{str(e)}")

    def load_table_data(self, silent=False):
        """加载表格数据"""
        try:
            offset = (self.current_page - 1) * self.page_size
            if self.current_search_text:
                if self.current_filter_type == "规则编号":
                    try:
                        total, page_rows = self.get_rule_search_result(self.current_page)
                        self.total_records = total
                        self.total_pages = max(1, (self.total_records + self.page_size - 1) // self.page_size)
                        self.update_table_with_data(page_rows)
                        self.update_pagination_ui()
                    except ValueError as e:
                        QMessageBox.warning(self, "输入错误", f"{str(e)}")
                        self.table.setRowCount(0)
                        self.update_pagination_ui()
                        return
                else:
                    conditions = []
                    params = []
                    if self.current_filter_type == "文件名":
                        conditions.append("file_name LIKE ?")
                        params.append(f"%{self.current_search_text}%")
                    else:  # 最小敏感信息数
                        try:
                            min_count = int(self.current_search_text)
                            conditions.append("total_sensitive_count >= ?")
                            params.append(min_count)
                        except ValueError:
                            self.table.setRowCount(0)
                            self.update_pagination_ui()
                            return
                    query = f"SELECT file_name, total_sensitive_count, md5, rule_numbers, detect_time, file_path FROM detection_results WHERE {' AND '.join(conditions)} LIMIT ? OFFSET ?"
                    params.extend([self.page_size, offset])
                    self.cursor.execute(query, params)
                    rows = self.cursor.fetchall()
                    self.update_table_with_data(rows)
                    self.update_pagination_ui()
            else:
                query = "SELECT file_name, total_sensitive_count, md5, rule_numbers, detect_time, file_path FROM detection_results LIMIT ? OFFSET ?"
                params = [self.page_size, offset]
                self.cursor.execute(query, params)
                rows = self.cursor.fetchall()
                self.update_table_with_data(rows)
                self.update_pagination_ui()
            # 先断开已有的绑定，再绑定一次
            try:
                self.table.cellClicked.disconnect()
            except Exception:
                pass
            self.table.cellClicked.connect(self.show_file_path)
            self.update_pagination_ui()
            # 只在非静默模式下且没有结果时弹窗
            if not silent and self.table.rowCount() == 0:
                QMessageBox.information(self, "搜索结果", "未找到匹配的记录")
        except sqlite3.Error as e:
            QMessageBox.warning(self, "数据加载错误", f"加载数据时发生错误：{str(e)}")

    def update_pagination_ui(self):
        """更新分页UI状态"""
        self.page_label.setText(f"第 {self.current_page}/{self.total_pages} 页")
        self.page_input.setText(str(self.current_page))
        self.prev_btn.setEnabled(self.current_page > 1)
        self.next_btn.setEnabled(self.current_page < self.total_pages)

    def prev_page(self):
        """上一页"""
        if self.current_page > 1:
            self.current_page -= 1
            self.load_table_data()

    def next_page(self):
        """下一页"""
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.load_table_data()

    def jump_to_page(self):
        """跳转到指定页"""
        try:
            page = int(self.page_input.text())
            if page < 1:
                page = 1
            elif page > self.total_pages:
                page = self.total_pages
                QMessageBox.information(self, "提示", "已跳转到最后一页")
            
            if page != self.current_page:
                self.current_page = page
                self.load_table_data()
        except ValueError:
            self.page_input.setText(str(self.current_page))

    def update_search_placeholder(self):
        """更新搜索框的提示文本"""
        filter_type = self.filter_combo.currentText()
        self.current_filter_type = filter_type  # 更新当前筛选类型
        
        if filter_type == "文件名":
            self.search_edit.setPlaceholderText("输入文件名进行搜索")
            self.search_edit.setValidator(None)  # 清除验证器，允许所有字符
        elif filter_type == "规则编号":
            self.search_edit.setPlaceholderText("输入规则编号（用顿号、分隔）")
            self.search_edit.setValidator(None)  # 清除验证器，允许所有字符
        else:  # 最小敏感信息数
            self.search_edit.setPlaceholderText("输入最小敏感信息数")
            # 设置数字验证器
            self.search_edit.setValidator(QIntValidator(0, 999999))
        # 清空搜索框
        self.search_edit.clear()

    def search_files(self, silent=False):
        """搜索文件 - 规则编号完全包含匹配"""
        search_text = self.search_edit.text().strip()
        self.current_search_text = search_text
        self.current_filter_type = self.filter_combo.currentText()
        
        # 对规则编号进行预检查 
        if self.current_filter_type == "规则编号":
            for num_str in search_text.split('、'):
                num = num_str.strip()
                if not num.isdigit():
                    QMessageBox.warning(self, "输入错误", "规则编号必须为数字")
                    return  # 发现错误立即返回
        
        self.current_page = 1
        self.calculate_total_records()
        self.load_table_data(silent=silent)

    def update_table_with_data(self, rows):
        """使用查询结果更新表格"""
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            # 添加序号
            seq_item = QTableWidgetItem(str(i + 1 + (self.current_page - 1) * self.page_size))
            seq_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(i, 0, seq_item)
            # 原有数据列
            self.file_paths[i] = row[5]
            for j, value in enumerate(row[:5]):
                col = j + 1  # 列索引+1因为多了序号列
                if col == 4:  # 规则编号列
                    item = QTableWidgetItem("无" if row[1] == 0 else str(value) if value is not None else "")
                else:
                    item = QTableWidgetItem(str(value) if value is not None else "")
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(i, col, item)

    def show_file_path(self, row, column):
        # 文件名、MD5码、规则编号、发现时间都可弹窗显示完整信息
        col_titles = ["序号", "文件名", "敏感信息数", "MD5码", "规则编号", "发现时间"]      
        if column in [1, 3, 4, 5]:
            value = self.table.item(row, column).text()
            title = col_titles[column]
            # 文件名列显示文件路径，其它列显示内容本身
            if column == 1 and row in self.file_paths:
                content = self.file_paths[row]
            else:
                content = value
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle(title)
            msg_box.setText(content)
            msg_box.setStyleSheet("QLabel{color: black;}")
            msg_box.exec_()
            
    def refresh_table_data(self):
        """刷新表格数据"""
        try:
            # 使用当前搜索状态进行刷新
            if self.current_search_text:
                # 如果有搜索条件，重新计算总数并加载数据
                self.calculate_total_records()
                self.load_table_data(silent=True)
            else:
                # 没有搜索条件，刷新所有数据
                self.calculate_total_records()
                self.load_table_data(silent=True)
                
        except sqlite3.Error as e:
            QMessageBox.warning(self, "数据刷新错误", f"刷新数据时发生错误：{str(e)}")

    def closeEvent(self, event):
        # 停止定时器
        self.refresh_timer.stop()
        # 关闭数据库连接
        self.conn.close()
        event.accept()

    def resizeEvent(self, event):
        """
        保证聊天按钮始终固定在主窗口右下角。
        如需调整按钮大小或间距，可修改move的偏移量。
        本方法会自动在窗口尺寸变化时调用。
        """
        self.chat_btn.move(self.width() - 88, self.height() - 88)
        # 更新聊天侧边栏尺寸和位置
        if self.chat_sidebar:
            self.chat_sidebar.update_size()
        super().resizeEvent(event)

    def open_chat_copilot(self):
        """
        打开聊天助手侧边栏
        """
        if self.chat_sidebar is None:
            self.chat_sidebar = ChatCopilotSidebar(self)
        
        if not self.chat_sidebar.visible:
            self.chat_sidebar.show_sidebar()
        else:
            self.chat_sidebar.hide_sidebar()


def main():
    """主函数，添加错误处理"""
    try:
        # 检查PyQt5是否正确安装
        print("正在检查PyQt5安装...")
        app = QApplication(sys.argv)
        print("PyQt5应用程序创建成功")
        
        # 检查数据库文件
        script_dir = os.path.dirname(os.path.abspath(__file__))
        db_path = os.path.join(script_dir, "output.db")
        print(f"数据库路径: {db_path}")
        
        if not os.path.exists(db_path):
            print(f"警告: 数据库文件不存在: {db_path}")
            # 创建一个空的数据库文件用于测试
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS detection_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_name TEXT,
                    total_sensitive_count INTEGER,
                    md5 TEXT,
                    rule_numbers TEXT,
                    detect_time TEXT,
                    file_path TEXT
                )
            ''')
            conn.commit()
            conn.close()
            print("已创建测试数据库")
        else:
            print("数据库文件存在")
        
        # 创建主窗口
        print("正在创建主窗口...")
        window = SensitiveFileWindow()
        print("主窗口创建成功")
        
        # 显示窗口
        window.show()
        print("窗口显示成功，应用程序启动完成")
        
        # 运行应用程序
        sys.exit(app.exec_())
        
    except ImportError as e:
        print(f"导入错误: {e}")
        print("请确保已安装PyQt5:")
        print("pip install PyQt5")
        return 1
    except Exception as e:
        print(f"启动时发生错误: {e}")
        print("详细错误信息:")
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    main()