import sys
import os
import json
import sqlite3
import subprocess
import webbrowser
import shutil
from pathlib import Path
from datetime import datetime

import requests
import keyring

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QTextEdit, QTabWidget, QListWidget, QListWidgetItem,
    QComboBox, QMessageBox, QFileDialog, QInputDialog,
    QFrame, QScrollArea, QSplitter, QCheckBox,
    QProgressBar
)

# =========================================================
# FORGE ULTIMATE CONFIGURATION
# =========================================================

APP_NAME = "FORGE Ultimate"

ROOT = Path.home() / "FORGE"
ROOT.mkdir(exist_ok=True)

DB_PATH = ROOT / "forge.db"
PROJECTS_DIR = ROOT / "Projects"
PROJECTS_DIR.mkdir(exist_ok=True)

PROVIDERS = {
    "OpenAI": {
        "model": "gpt-4.1-mini",
        "url": "https://api.openai.com/v1/chat/completions"
    },
    "Gemini": {
        "model": "gemini-2.5-flash",
        "url": "https://generativelanguage.googleapis.com/v1beta"
    },
    "DeepSeek": {
        "model": "deepseek-chat",
        "url": "https://api.deepseek.com/chat/completions"
    },
    "Ollama": {
        "model": "qwen2.5:3b",
        "url": "http://localhost:11434/api/chat"
    }
}

AGENTS = {
    "Engineering Agent": (
        "You are a mechanical and engineering design expert. "
        "Help with mechanisms, materials, CAD and technical design."
    ),
    "Robotics Agent": (
        "You specialize in robotics, LEGO SPIKE, FLL, FTC, "
        "sensors, motors, control systems and robot programming."
    ),
    "Coding Agent": (
        "You are a senior software engineer. Write, analyze, "
        "debug and improve software."
    ),
    "Research Agent": (
        "You are a research analyst. Separate verified facts "
        "from assumptions and explain your reasoning."
    ),
    "CAD Agent": (
        "You specialize in parametric CAD, FreeCAD, geometry, "
        "technical drawings and 3D engineering."
    ),
    "Optimization Agent": (
        "Analyze designs and workflows for efficiency, "
        "reliability, performance and maintainability."
    ),
    "Security Agent": (
        "Review software for security problems and unsafe practices."
    )
}


# =========================================================
# DATABASE
# =========================================================

class Database:

    def __init__(self):
        self.conn = sqlite3.connect(DB_PATH)

        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS projects(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                description TEXT,
                path TEXT,
                created TEXT
            )
        """)

        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS applications(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                path TEXT,
                category TEXT
            )
        """)

        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS history(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT,
                message TEXT,
                timestamp TEXT
            )
        """)

        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS workflows(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                description TEXT,
                created TEXT
            )
        """)

        self.conn.commit()

    def execute(self, query, values=()):
        result = self.conn.execute(query, values)
        self.conn.commit()
        return result

    def projects(self):
        return self.execute(
            "SELECT id,name,description,path FROM projects"
        ).fetchall()

    def applications(self):
        return self.execute(
            "SELECT id,name,path,category FROM applications"
        ).fetchall()

    def history(self):
        return self.execute(
            "SELECT role,message,timestamp FROM history ORDER BY id DESC LIMIT 100"
        ).fetchall()


# =========================================================
# SECURE API KEY STORAGE
# =========================================================

class KeyManager:

    SERVICE = "FORGE Ultimate"

    @staticmethod
    def get(provider):
        try:
            return keyring.get_password(
                KeyManager.SERVICE, provider
            )
        except Exception:
            return None

    @staticmethod
    def save(provider, key):
        keyring.set_password(
            KeyManager.SERVICE, provider, key
        )

    @staticmethod
    def remove(provider):
        try:
            keyring.delete_password(
                KeyManager.SERVICE, provider
            )
        except Exception:
            pass


# =========================================================
# AI ENGINE
# =========================================================

class AIEngine:

    @staticmethod
    def call(provider, prompt, system=None):

        config = PROVIDERS[provider]
        model = config["model"]

        system = system or (
            "You are FORGE AI, an intelligent engineering "
            "and programming assistant. Be accurate, useful "
            "and transparent about uncertainty."
        )

        if provider == "Ollama":

            response = requests.post(
                config["url"],
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt}
                    ],
                    "stream": False
                },
                timeout=240
            )

            response.raise_for_status()

            return response.json()["message"]["content"]

        key = KeyManager.get(provider)

        if not key:
            raise RuntimeError(
                f"API key missing for {provider}."
            )

        if provider in ("OpenAI", "DeepSeek"):

            response = requests.post(
                config["url"],
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt}
                    ]
                },
                timeout=180
            )

            response.raise_for_status()

            return response.json()["choices"][0][
                "message"
            ]["content"]

        if provider == "Gemini":

            url = (
                config["url"] +
                f"/models/{model}:generateContent"
            )

            response = requests.post(
                url,
                params={"key": key},
                json={
                    "systemInstruction": {
                        "parts": [{"text": system}]
                    },
                    "contents": [{
                        "parts": [{"text": prompt}]
                    }]
                },
                timeout=180
            )

            response.raise_for_status()

            return response.json()["candidates"][0][
                "content"
            ]["parts"][0]["text"]

        raise RuntimeError("Unknown provider.")

    @staticmethod
    def available():

        result = []

        for provider in ("OpenAI", "Gemini", "DeepSeek"):
            if KeyManager.get(provider):
                result.append(provider)

        result.append("Ollama")

        return result

    @staticmethod
    def automatic(prompt):

        available = AIEngine.available()

        lower = prompt.lower()

        if any(word in lower for word in (
            "cad", "mechanism", "robot", "engineering",
            "mecanic", "robotică", "mecanism"
        )):
            preferred = ["OpenAI", "DeepSeek", "Gemini"]

        elif any(word in lower for word in (
            "research", "research", "cercetare",
            "explain", "explică"
        )):
            preferred = ["Gemini", "OpenAI", "DeepSeek"]

        elif any(word in lower for word in (
            "python", "code", "program", "debug"
        )):
            preferred = ["DeepSeek", "OpenAI", "Gemini"]

        else:
            preferred = ["OpenAI", "Gemini", "DeepSeek"]

        for provider in preferred:
            if provider in available:
                return provider

        return "Ollama"


# =========================================================
# MULTI-AGENT ORCHESTRATOR
# =========================================================

class Orchestrator:

    @staticmethod
    def run(prompt, mode, selected, agent):

        system = AGENTS.get(agent)

        if mode == "AUTO":
            provider = AIEngine.automatic(prompt)

            return (
                f"Selected model: {provider}\n\n" +
                AIEngine.call(provider, prompt, system)
            )

        if mode == "LOCAL":
            return AIEngine.call("Ollama", prompt, system)

        if mode == "MANUAL":
            return AIEngine.call(selected, prompt, system)

        providers = [
            p for p in AIEngine.available()
            if p != "Ollama"
        ]

        if mode == "COLLABORATION":

            if len(providers) < 2:
                raise RuntimeError(
                    "Collaboration requires at least two "
                    "configured cloud providers."
                )

            results = []

            for provider in providers:

                answer = AIEngine.call(
                    provider,
                    prompt,
                    system
                )

                results.append(
                    f"--- {provider} ---\n{answer}"
                )

            synthesis_prompt = (
                "Analyze these independent AI answers. "
                "Identify agreements, contradictions and "
                "uncertainties. Produce one carefully "
                "reasoned final answer.\n\n" +
                "\n\n".join(results)
            )

            synthesizer = providers[0]

            final = AIEngine.call(
                synthesizer,
                synthesis_prompt
            )

            return (
                "MULTI-AGENT COLLABORATION\n\n" +
                "\n\n".join(results) +
                "\n\nFORGE SYNTHESIS\n\n" + final
            )

        if mode == "DEBATE":

            if len(providers) < 2:
                raise RuntimeError(
                    "Debate requires at least two "
                    "configured cloud providers."
                )

            first = AIEngine.call(
                providers[0],
                prompt,
                system
            )

            critique = AIEngine.call(
                providers[1],
                "Critically examine this solution. "
                "Identify errors, unsupported claims "
                "and possible improvements:\n\n" + first
            )

            final = AIEngine.call(
                providers[0],
                "Improve your original answer using this "
                "independent critique. Do not accept "
                "incorrect criticism blindly.\n\n"
                "ORIGINAL:\n" + first +
                "\n\nCRITIQUE:\n" + critique
            )

            return (
                "INITIAL SOLUTION\n" + first +
                "\n\nINDEPENDENT CRITIQUE\n" + critique +
                "\n\nFINAL SOLUTION\n" + final
            )

        if mode == "EXPERT PANEL":

            if len(providers) < 2:
                raise RuntimeError(
                    "Expert Panel requires at least two "
                    "configured cloud providers."
                )

            answers = []

            for index, provider in enumerate(providers):

                role = [
                    "Analyze the technical problem.",
                    "Check the solution for errors.",
                    "Suggest improvements and alternatives."
                ][index % 3]

                answer = AIEngine.call(
                    provider,
                    role + "\n\n" + prompt
                )

                answers.append(
                    f"{provider}:\n{answer}"
                )

            return "\n\n".join(answers)

        raise RuntimeError("Unknown AI mode.")


# =========================================================
# WORKER THREAD
# =========================================================

class AIWorker(QThread):

    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, prompt, mode, provider, agent):
        super().__init__()

        self.prompt = prompt
        self.mode = mode
        self.provider = provider
        self.agent = agent

    def run(self):

        try:
            result = Orchestrator.run(
                self.prompt,
                self.mode,
                self.provider,
                self.agent
            )

            self.completed.emit(result)

        except Exception as error:
            self.failed.emit(str(error))


# =========================================================
# DESIGN
# =========================================================

STYLE = """
QMainWindow, QWidget {
    background: #10131A;
    color: #E8ECF3;
    font-family: Segoe UI;
    font-size: 10pt;
}

QPushButton {
    background: #252D3A;
    border: 1px solid #3A4658;
    border-radius: 7px;
    padding: 10px;
}

QPushButton:hover {
    background: #35435A;
}

QLineEdit, QTextEdit, QListWidget, QComboBox {
    background: #191F2A;
    border: 1px solid #364153;
    border-radius: 7px;
    padding: 9px;
    color: #F0F2F6;
}

QTabWidget::pane {
    border: 0px;
}

QTabBar::tab {
    background: #171C25;
    padding: 12px 17px;
    margin: 2px;
    border-radius: 6px;
}

QTabBar::tab:selected {
    background: #34435C;
}

QLabel#Title {
    font-size: 24pt;
    font-weight: bold;
}

QLabel#Subtitle {
    color: #929EAF;
}

QFrame#Card {
    background: #191F2A;
    border: 1px solid #303B4D;
    border-radius: 12px;
}

QScrollArea {
    border: none;
}

QProgressBar {
    background: #202734;
    border: none;
    border-radius: 5px;
    height: 9px;
}

QProgressBar::chunk {
    background: #578BDA;
    border-radius: 5px;
}
"""


# =========================================================
# MAIN APPLICATION
# =========================================================

class FORGE(QMainWindow):

    def __init__(self):

        super().__init__()

        self.db = Database()
        self.worker = None
        self.current_project = None

        self.setWindowTitle(APP_NAME)
        self.resize(1500, 950)
        self.setMinimumSize(950, 650)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.build_dashboard()
        self.build_ai()
        self.build_agents()
        self.build_projects()
        self.build_engineering()
        self.build_coding()
        self.build_automation()
        self.build_research()
        self.build_applications()
        self.build_files()
        self.build_github()
        self.build_activity()
        self.build_settings()

        self.refresh_all()

    # -----------------------------------------------------
    # SCROLLABLE PAGE SYSTEM
    # -----------------------------------------------------

    def create_page(self, name):

        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(20, 20, 20, 20)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(15)

        scroll.setWidget(content)

        page_layout.addWidget(scroll)

        self.tabs.addTab(page, name)

        return content_layout

    def heading(self, layout, title, subtitle=""):

        label = QLabel(title)
        label.setObjectName("Title")
        layout.addWidget(label)

        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("Subtitle")
            layout.addWidget(sub)

    def card(self, layout, title):

        frame = QFrame()
        frame.setObjectName("Card")

        inner = QVBoxLayout(frame)
        inner.setContentsMargins(17, 15, 17, 15)

        label = QLabel(title)
        label.setStyleSheet(
            "font-size: 15pt; font-weight: bold;"
        )

        inner.addWidget(label)
        layout.addWidget(frame)

        return inner

    def button(self, layout, title, callback):

        btn = QPushButton(title)
        btn.clicked.connect(callback)
        layout.addWidget(btn)

        return btn

    def refresh_all(self):

        self.refresh_dashboard()
        self.refresh_projects()
        self.refresh_apps()
        self.refresh_activity()
        self.refresh_status()

    # -----------------------------------------------------
    # DASHBOARD
    # -----------------------------------------------------

    def build_dashboard(self):

        layout = self.create_page("Dashboard")

        self.heading(
            layout,
            "FORGE Ultimate",
            "Your intelligent engineering workspace."
        )

        stats = self.card(layout, "Workspace overview")

        self.stats_label = QLabel()
        self.stats_label.setStyleSheet("font-size: 16pt;")
        stats.addWidget(self.stats_label)

        recent = self.card(layout, "Recent projects")

        self.dashboard_list = QListWidget()
        recent.addWidget(self.dashboard_list)

        actions = self.card(layout, "Quick actions")

        self.button(
            actions, "Create project", self.new_project
        )

        self.button(
            actions, "Open FORGE AI",
            lambda: self.tabs.setCurrentIndex(1)
        )

        self.button(
            actions, "Open Engineering Lab",
            lambda: self.tabs.setCurrentIndex(4)
        )

        self.button(
            actions, "Open Coding Lab",
            lambda: self.tabs.setCurrentIndex(5)
        )

        self.button(
            actions, "Open Automation",
            lambda: self.tabs.setCurrentIndex(6)
        )

        layout.addStretch()

    def refresh_dashboard(self):

        projects = self.db.projects()
        apps = self.db.applications()

        self.stats_label.setText(
            f"Projects: {len(projects)}     "
            f"Applications: {len(apps)}     "
            f"AI providers: {len(AIEngine.available())}"
        )

        self.dashboard_list.clear()

        for project in projects[-10:]:
            self.dashboard_list.addItem(project[1])

    # -----------------------------------------------------
    # FORGE AI
    # -----------------------------------------------------

    def build_ai(self):

        layout = self.create_page("FORGE AI")

        self.heading(
            layout,
            "FORGE AI",
            "Central intelligence and multi-agent orchestration."
        )

        controls = self.card(layout, "Orchestration settings")

        self.mode = QComboBox()
        self.mode.addItems([
            "AUTO",
            "MANUAL",
            "LOCAL",
            "COLLABORATION",
            "DEBATE",
            "EXPERT PANEL"
        ])

        self.provider = QComboBox()
        self.provider.addItems(PROVIDERS.keys())

        self.agent = QComboBox()
        self.agent.addItems(["General Assistant"] + list(AGENTS))

        controls.addWidget(QLabel("AI mode"))
        controls.addWidget(self.mode)

        controls.addWidget(QLabel("Provider"))
        controls.addWidget(self.provider)

        controls.addWidget(QLabel("Specialist"))
        controls.addWidget(self.agent)

        conversation = self.card(layout, "Conversation")

        self.ai_output = QTextEdit()
        self.ai_output.setReadOnly(True)
        self.ai_output.setMinimumHeight(320)

        conversation.addWidget(self.ai_output)

        self.ai_input = QTextEdit()
        self.ai_input.setPlaceholderText(
            "Describe your task, problem or project..."
        )
        self.ai_input.setMinimumHeight(110)

        conversation.addWidget(self.ai_input)

        self.ai_progress = QProgressBar()
        self.ai_progress.setRange(0, 0)
        self.ai_progress.hide()

        conversation.addWidget(self.ai_progress)

        self.button(
            conversation, "Send to FORGE AI", self.send_ai
        )

        self.button(
            conversation, "Clear conversation",
            self.ai_output.clear
        )

        layout.addStretch()

    def send_ai(self):

        prompt = self.ai_input.toPlainText().strip()

        if not prompt:
            return

        if self.worker and self.worker.isRunning():
            QMessageBox.information(
                self, "FORGE", "An AI task is already running."
            )
            return

        mode = self.mode.currentText()
        provider = self.provider.currentText()
        agent = self.agent.currentText()

        system = AGENTS.get(agent)

        self.ai_output.append(
            f"\nYOU:\n{prompt}\n\nFORGE AI: Processing...\n"
        )

        self.ai_input.clear()
        self.ai_progress.show()

        self.worker = AIWorker(
            prompt, mode, provider, agent
        )

        self.worker.completed.connect(self.ai_success)
        self.worker.failed.connect(self.ai_error)
        self.worker.finished.connect(
            lambda: self.ai_progress.hide()
        )

        self.worker.start()

    def ai_success(self, result):

        self.ai_output.append(
            "\nFORGE AI:\n" + result + "\n"
        )

        self.db.execute(
            "INSERT INTO history VALUES(NULL,?,?,?)",
            (
                "assistant",
                result,
                datetime.now().isoformat()
            )
        )

        self.refresh_activity()

    def ai_error(self, error):

        self.ai_output.append(
            "\nFORGE ERROR:\n" + error + "\n"
        )

    # -----------------------------------------------------
    # AI AGENTS
    # -----------------------------------------------------

    def build_agents(self):

        layout = self.create_page("AI Agents")

        self.heading(
            layout,
            "AI Agents",
            "Specialist roles coordinated by FORGE AI."
        )

        for name, description in AGENTS.items():

            inner = self.card(layout, name)

            inner.addWidget(
                QLabel(description)
            )

            self.button(
                inner,
                "Use this agent",
                lambda checked=False, n=name:
                self.select_agent(n)
            )

    def select_agent(self, name):

        self.agent.setCurrentText(name)
        self.tabs.setCurrentIndex(1)

    # -----------------------------------------------------
    # PROJECT MANAGER
    # -----------------------------------------------------

    def build_projects(self):

        layout = self.create_page("Projects")

        self.heading(
            layout,
            "Project Manager",
            "Manage your engineering and software projects."
        )

        controls = self.card(layout, "Project actions")

        self.button(
            controls, "New project", self.new_project
        )

        self.button(
            controls, "Open project folder", self.open_project
        )

        self.button(
            controls, "Delete project entry",
            self.delete_project
        )

        listing = self.card(layout, "Your projects")

        self.project_list = QListWidget()
        self.project_list.setMinimumHeight(300)

        listing.addWidget(self.project_list)

        self.project_details = QTextEdit()
        self.project_details.setReadOnly(True)
        self.project_details.setMaximumHeight(150)

        listing.addWidget(self.project_details)

        self.project_list.currentItemChanged.connect(
            self.show_project_details
        )

    def refresh_projects(self):

        self.project_list.clear()

        for project in self.db.projects():

            item = QListWidgetItem(
                f"{project[1]}  |  {project[3]}"
            )

            item.setData(
                Qt.ItemDataRole.UserRole, project[0]
            )

            self.project_list.addItem(item)

    def new_project(self):

        name, ok = QInputDialog.getText(
            self, "New project", "Project name:"
        )

        if not ok or not name.strip():
            return

        description, ok = QInputDialog.getText(
            self, "New project", "Description:"
        )

        if not ok:
            description = ""

        folder = QFileDialog.getExistingDirectory(
            self, "Choose project folder"
        )

        if not folder:
            folder = str(PROJECTS_DIR / name)
            Path(folder).mkdir(parents=True, exist_ok=True)

        self.db.execute(
            "INSERT INTO projects VALUES(NULL,?,?,?,?)",
            (
                name,
                description,
                folder,
                datetime.now().isoformat()
            )
        )

        self.refresh_all()

    def selected_project(self):

        item = self.project_list.currentItem()

        if not item:
            return None

        project_id = item.data(Qt.ItemDataRole.UserRole)

        return next(
            (p for p in self.db.projects() if p[0] == project_id),
            None
        )

    def show_project_details(self, current, previous):

        if not current:
            return

        project_id = current.data(Qt.ItemDataRole.UserRole)

        project = next(
            (p for p in self.db.projects() if p[0] == project_id),
            None
        )

        if project:
            self.project_details.setText(
                f"Name: {project[1]}\n"
                f"Description: {project[2]}\n"
                f"Directory: {project[3]}"
            )

    def open_project(self):

        project = self.selected_project()

        if project and Path(project[3]).exists():
            os.startfile(project[3])

    def delete_project(self):

        project = self.selected_project()

        if not project:
            return

        answer = QMessageBox.question(
            self,
            "Delete project",
            "Delete the project entry from FORGE? "
            "Actual files will NOT be deleted."
        )

        if answer == QMessageBox.StandardButton.Yes:

            self.db.execute(
                "DELETE FROM projects WHERE id=?",
                (project[0],)
            )

            self.refresh_all()

    # -----------------------------------------------------
    # ENGINEERING LAB
    # -----------------------------------------------------

    def build_engineering(self):

        layout = self.create_page("Engineering")

        self.heading(
            layout,
            "Engineering Lab",
            "CAD, mechanical design, robotics and simulation."
        )

        tools = [
            (
                "CAD Generation",
                "Ask FORGE to generate parametric CAD scripts."
            ),
            (
                "Mechanical Design",
                "Analyze mechanisms, structures and components."
            ),
            (
                "Robotics",
                "Design robot systems, sensors and mechanisms."
            ),
            (
                "Simulation",
                "Prepare simulation plans and analyze results."
            ),
            (
                "Technical Drawings",
                "Generate technical drawing specifications."
            ),
            (
                "Optimization",
                "Improve reliability and performance."
            )
        ]

        for name, description in tools:

            inner = self.card(layout, name)
            inner.addWidget(QLabel(description))

            self.button(
                inner,
                "Start task",
                lambda checked=False, n=name:
                self.engineering_task(n)
            )

    def engineering_task(self, task):

        self.agent.setCurrentText("Engineering Agent")
        self.tabs.setCurrentIndex(1)

        self.ai_input.setPlainText(
            f"I want to perform this engineering task: {task}.\n"
            "Analyze the requirements, propose a workflow, "
            "and identify the tools needed."
        )

    # -----------------------------------------------------
    # CODING LAB
    # -----------------------------------------------------

    def build_coding(self):

        layout = self.create_page("Coding Lab")

        self.heading(
            layout,
            "Coding Lab",
            "AI-assisted software engineering."
        )

        inner = self.card(layout, "Coding tools")

        for task in [
            "Generate Python code",
            "Debug code",
            "Explain code",
            "Review architecture",
            "Generate tests",
            "Optimize performance",
            "Review security"
        ]:

            self.button(
                inner,
                task,
                lambda checked=False, t=task:
                self.coding_task(t)
            )

    def coding_task(self, task):

        self.agent.setCurrentText("Coding Agent")
        self.tabs.setCurrentIndex(1)

        self.ai_input.setPlainText(
            task + ". Please provide a complete, "
            "carefully explained solution."
        )

    # -----------------------------------------------------
    # AUTOMATION ENGINE
    # -----------------------------------------------------

    def build_automation(self):

        layout = self.create_page("Automation")

        self.heading(
            layout,
            "Automation Engine",
            "Build and manage workflows."
        )

        inner = self.card(layout, "Available actions")

        self.button(
            inner, "Open application",
            self.launch_any_application
        )

        self.button(
            inner, "Create project folder",
            self.create_folder
        )

        self.button(
            inner, "Create text file",
            self.create_text_file
        )

        self.button(
            inner, "Run Git status",
            self.git_status
        )

        info = self.card(layout, "Automation safety")

        info.addWidget(QLabel(
            "FORGE asks for confirmation before important "
            "changes. Generated code is not automatically "
            "executed."
        ))

    def create_folder(self):

        folder = QFileDialog.getExistingDirectory(
            self, "Choose parent directory"
        )

        if not folder:
            return

        name, ok = QInputDialog.getText(
            self, "Create folder", "Folder name:"
        )

        if ok and name.strip():

            target = Path(folder) / name

            if target.exists():
                QMessageBox.warning(
                    self, "FORGE", "Folder already exists."
                )
                return

            target.mkdir(parents=True)

            QMessageBox.information(
                self, "FORGE", "Folder created."
            )

    def create_text_file(self):

        path, _ = QFileDialog.getSaveFileName(
            self, "Create text file", "",
            "Text files (*.txt);;Python files (*.py)"
        )

        if not path:
            return

        text, ok = QInputDialog.getMultiLineText(
            self, "File content", "Content:"
        )

        if ok:

            Path(path).write_text(
                text, encoding="utf-8"
            )

            QMessageBox.information(
                self, "FORGE", "File created."
            )

    # -----------------------------------------------------
    # RESEARCH LAB
    # -----------------------------------------------------

    def build_research(self):

        layout = self.create_page("Research")

        self.heading(
            layout,
            "Research Lab",
            "AI-assisted research and technical analysis."
        )

        inner = self.card(layout, "Research tools")

        for task in [
            "Technical research",
            "Compare technologies",
            "Analyze documentation",
            "Evaluate design alternatives",
            "Create research report"
        ]:

            self.button(
                inner,
                task,
                lambda checked=False, t=task:
                self.research_task(t)
            )

        note = self.card(layout, "Research limitations")

        note.addWidget(QLabel(
            "AI providers do not automatically have live "
            "internet search in this version. Research answers "
            "must be checked against reliable sources."
        ))

    def research_task(self, task):

        self.agent.setCurrentText("Research Agent")
        self.tabs.setCurrentIndex(1)

        self.ai_input.setPlainText(
            task + ". Provide a structured analysis, "
            "identify uncertainties and suggest sources "
            "that should be verified."
        )

    # -----------------------------------------------------
    # APPLICATION LIBRARY
    # -----------------------------------------------------

    def build_applications(self):

        layout = self.create_page("Applications")

        self.heading(
            layout,
            "Application Library",
            "Manage and launch your installed programs."
        )

        inner = self.card(layout, "Actions")

        self.button(
            inner, "Add application", self.add_application
        )

        self.button(
            inner, "Launch selected", self.launch_application
        )

        self.button(
            inner, "Remove selected", self.remove_application
        )

        listing = self.card(layout, "Applications")

        self.app_list = QListWidget()
        self.app_list.setMinimumHeight(300)

        listing.addWidget(self.app_list)

    def refresh_apps(self):

        self.app_list.clear()

        for app in self.db.applications():

            item = QListWidgetItem(
                f"{app[1]} ({app[3]})\n{app[2]}"
            )

            item.setData(
                Qt.ItemDataRole.UserRole, app[0]
            )

            self.app_list.addItem(item)

    def add_application(self):

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose application",
            "",
            "Applications (*.exe *.lnk);;All files (*.*)"
        )

        if not path:
            return

        name = Path(path).stem

        category, ok = QInputDialog.getText(
            self, "Category", "Category:",
            text="Engineering"
        )

        if not ok:
            return

        self.db.execute(
            "INSERT INTO applications VALUES(NULL,?,?,?)",
            (name, path, category)
        )

        self.refresh_all()

    def launch_application(self):

        item = self.app_list.currentItem()

        if not item:
            return

        app_id = item.data(Qt.ItemDataRole.UserRole)

        app = next(
            (a for a in self.db.applications() if a[0] == app_id),
            None
        )

        if app and Path(app[2]).exists():
            os.startfile(app[2])

        else:
            QMessageBox.warning(
                self, "FORGE", "Application not found."
            )

    def remove_application(self):

        item = self.app_list.currentItem()

        if not item:
            return

        app_id = item.data(Qt.ItemDataRole.UserRole)

        self.db.execute(
            "DELETE FROM applications WHERE id=?",
            (app_id,)
        )

        self.refresh_all()

    def launch_any_application(self):

        self.tabs.setCurrentIndex(8)

    # -----------------------------------------------------
    # FILE MANAGER
    # -----------------------------------------------------

    def build_files(self):

        layout = self.create_page("File Manager")

        self.heading(
            layout,
            "File Manager",
            "Browse and organize project files."
        )

        inner = self.card(layout, "File operations")

        self.button(
            inner, "Browse files", self.browse_files
        )

        self.button(
            inner, "Open selected file", self.open_file
        )

        self.file_list = QListWidget()
        self.file_list.setMinimumHeight(350)

        inner.addWidget(self.file_list)

        self.selected_file = None

    def browse_files(self):

        folder = QFileDialog.getExistingDirectory(
            self, "Choose directory"
        )

        if not folder:
            return

        self.file_list.clear()

        for path in Path(folder).iterdir():

            item = QListWidgetItem(
                ("[DIR] " if path.is_dir() else "[FILE] ") +
                path.name
            )

            item.setData(
                Qt.ItemDataRole.UserRole, str(path)
            )

            self.file_list.addItem(item)

    def open_file(self):

        item = self.file_list.currentItem()

        if not item:
            return

        path = Path(
            item.data(Qt.ItemDataRole.UserRole)
        )

        if path.exists():
            os.startfile(path)

    # -----------------------------------------------------
    # GITHUB
    # -----------------------------------------------------

    def build_github(self):

        layout = self.create_page("GitHub")

        self.heading(
            layout,
            "GitHub Integration",
            "Manage local Git repositories."
        )

        inner = self.card(layout, "Repository tools")

        self.repo_path = QLineEdit()
        self.repo_path.setPlaceholderText(
            "Repository directory..."
        )

        inner.addWidget(self.repo_path)

        self.button(
            inner, "Choose repository",
            self.choose_repository
        )

        self.button(
            inner, "Git status", self.git_status
        )

        self.button(
            inner, "Git log", self.git_log
        )

        self.button(
            inner, "Pull", self.git_pull
        )

        self.button(
            inner, "Push", self.git_push
        )

        self.button(
            inner, "Commit changes", self.git_commit
        )

        self.git_output = QTextEdit()
        self.git_output.setReadOnly(True)
        self.git_output.setMinimumHeight(300)

        inner.addWidget(self.git_output)

    def choose_repository(self):

        folder = QFileDialog.getExistingDirectory(
            self, "Choose Git repository"
        )

        if folder:
            self.repo_path.setText(folder)

    def git_command(self, args):

        folder = self.repo_path.text().strip()

        if not folder or not Path(folder).exists():

            self.git_output.setText(
                "Choose a valid repository first."
            )
            return None

        try:

            result = subprocess.run(
                ["git"] + args,
                cwd=folder,
                capture_output=True,
                text=True,
                timeout=60
            )

            output = result.stdout + result.stderr

            self.git_output.setText(output)

            return result

        except Exception as error:

            self.git_output.setText(str(error))
            return None

    def git_status(self):
        self.git_command(["status"])

    def git_log(self):
        self.git_command(["log", "-5", "--oneline"])

    def git_pull(self):

        answer = QMessageBox.question(
            self, "Git pull",
            "Pull changes from the remote repository?"
        )

        if answer == QMessageBox.StandardButton.Yes:
            self.git_command(["pull"])

    def git_push(self):

        answer = QMessageBox.question(
            self, "Git push",
            "Push committed changes to the remote repository?"
        )

        if answer == QMessageBox.StandardButton.Yes:
            self.git_command(["push"])

    def git_commit(self):

        message, ok = QInputDialog.getText(
            self, "Git commit", "Commit message:"
        )

        if not ok or not message.strip():
            return

        answer = QMessageBox.question(
            self, "Confirm commit",
            "Stage all changes and create a commit?"
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        result = self.git_command(["add", "-A"])

        if result is None or result.returncode != 0:
            return

        self.git_command(["commit", "-m", message])

    # -----------------------------------------------------
    # ACTIVITY CENTER
    # -----------------------------------------------------

    def build_activity(self):

        layout = self.create_page("Activity")

        self.heading(
            layout,
            "Activity Center",
            "Recent FORGE AI activity."
        )

        inner = self.card(layout, "History")

        self.activity_list = QListWidget()
        self.activity_list.setMinimumHeight(400)

        inner.addWidget(self.activity_list)

        self.button(
            inner, "Refresh history", self.refresh_activity
        )

    def refresh_activity(self):

        self.activity_list.clear()

        for role, message, timestamp in self.db.history():

            preview = message.replace("\n", " ")[:180]

            self.activity_list.addItem(
                f"{timestamp} | {role}: {preview}"
            )

    # -----------------------------------------------------
    # SETTINGS
    # -----------------------------------------------------

    def build_settings(self):

        layout = self.create_page("Settings")

        self.heading(
            layout,
            "Settings",
            "Configure AI providers and workspace."
        )

        self.provider_labels = {}

        for provider in PROVIDERS:

            inner = self.card(layout, provider)

            status = QLabel()
            self.provider_labels[provider] = status

            inner.addWidget(status)

            if provider != "Ollama":

                field = QLineEdit()
                field.setEchoMode(
                    QLineEdit.EchoMode.Password
                )

                field.setPlaceholderText(
                    "Enter API key..."
                )

                inner.addWidget(field)

                self.button(
                    inner,
                    "Save API key",
                    lambda checked=False,
                    p=provider,
                    f=field: self.save_key(p, f)
                )

                self.button(
                    inner,
                    "Remove API key",
                    lambda checked=False,
                    p=provider: self.remove_key(p)
                )

            else:

                self.button(
                    inner,
                    "Check Ollama",
                    self.check_ollama
                )

                self.button(
                    inner,
                    "Install recommended local model",
                    self.install_ollama_model
                )

        inner = self.card(layout, "Workspace")

        inner.addWidget(
            QLabel(f"Data directory: {ROOT}")
        )

        self.button(
            inner,
            "Open FORGE data directory",
            lambda: os.startfile(str(ROOT))
        )

        self.refresh_status()

    def save_key(self, provider, field):

        key = field.text().strip()

        if not key:
            QMessageBox.warning(
                self, "FORGE", "Enter an API key."
            )
            return

        try:

            KeyManager.save(provider, key)
            field.clear()

            self.refresh_status()

            QMessageBox.information(
                self, "FORGE", "API key saved securely."
            )

        except Exception as error:

            QMessageBox.critical(
                self, "FORGE", str(error)
            )

    def remove_key(self, provider):

        KeyManager.remove(provider)
        self.refresh_status()

    def refresh_status(self):

        if not hasattr(self, "provider_labels"):
            return

        for provider, label in self.provider_labels.items():

            if provider == "Ollama":

                label.setText(
                    "Local AI — no API key required."
                )

            elif KeyManager.get(provider):

                label.setText("● API key configured")
                label.setStyleSheet("color: #63D69A;")

            else:

                label.setText("○ API key not configured")
                label.setStyleSheet("color: #D4A55D;")

    def check_ollama(self):

        try:

            response = requests.get(
                "http://localhost:11434/api/tags",
                timeout=5
            )

            response.raise_for_status()

            models = [
                m["name"]
                for m in response.json().get("models", [])
            ]

            QMessageBox.information(
                self,
                "Ollama",
                "Available models:\n" +
                ("\n".join(models) if models else "None installed")
            )

        except Exception as error:

            QMessageBox.warning(
                self, "Ollama", str(error)
            )

    def install_ollama_model(self):

        answer = QMessageBox.question(
            self,
            "Install model",
            "Download qwen2.5:3b using Ollama? "
            "This requires internet and disk space."
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:

            subprocess.Popen(
                ["ollama", "pull", "qwen2.5:3b"],
                creationflags=getattr(
                    subprocess, "CREATE_NEW_CONSOLE", 0
                )
            )

            QMessageBox.information(
                self,
                "Ollama",
                "Model download started in a new terminal."
            )

        except Exception as error:

            QMessageBox.warning(
                self, "Ollama", str(error)
            )


# =========================================================
# STARTUP
# =========================================================

def main():

    app = QApplication(sys.argv)

    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)

    window = FORGE()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()