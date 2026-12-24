from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen, QFont
from PySide6.QtCore import Qt

def logo():
    pix=QPixmap(128,128)
    pix.fill(Qt.transparent)
    p=QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#60e5c3"))
    p.drawRoundedRect(4,4,120,120,31,31)
    p.setPen(QPen(QColor("#122027"),10,Qt.SolidLine,Qt.RoundCap))
    for i,h in enumerate([12,34,22,40,15]):
        p.drawLine(26+i*19,64-h,26+i*19,64+h)
    p.end()
    return QIcon(pix)

STYLE="""
* { font-family:"Microsoft YaHei UI"; font-size:13px; color:#e2e8f0; outline:none; }
QMainWindow, QDialog, QWidget#base { background:#15181f; }
QToolTip { background:#293440; color:white; padding:6px; border:1px solid #495766; }
QFrame#side { background:#11141a; border-right:1px solid #292f39; }
QFrame#deck { background:#1a1f28; border-top:1px solid #303845; }
QLabel#brand {font-family:"Segoe UI"; font-size:22px; font-weight:700; color:#f4f9fc;}
QLabel#section { color:#8995a8; font-size:12px; font-weight:600; }
QLabel#title { font-weight:600; font-size:17px; }
QLabel#hint { color:#98a6b9; font-size:12px; }
QLabel#time {font-family:Consolas; font-size:14px; color:#a3b7cc;}
QLabel#green {color:#63e0c3; font-weight:600;}
QLineEdit,QComboBox {background:#202631; border:1px solid #303845; border-radius:6px; padding:6px 10px; min-height:20px;}
QLineEdit:focus,QComboBox:hover {border:1px solid #51b9a6;}
QLineEdit#search {font-size:15px; padding:9px 13px; background:#1c222c;}
QComboBox {padding-right:18px;}
QComboBox::drop-down {border:none;width:20px;}
QComboBox QAbstractItemView,QMenu {background:#232b36; selection-background-color:#2b504e; padding:5px; border:1px solid #343e49;}
QMenu::item {padding:7px 14px;}
QMenu::item:selected {background:#324853;}
QPushButton { background:#262e39; border:1px solid #343f4e; padding:6px 13px; min-height:20px; border-radius:6px; font-weight:500;}
QPushButton:hover { background:#354251; }
QPushButton:pressed,QPushButton:checked {background:#1d4642;color:#73f6d5;border-color:#376861;}
QPushButton#primary {background:#62e3c2; border-color:#62e3c2; color:#102a25; font-weight:bold;}
QPushButton#primary:hover {background:#8cf6da;}
QPushButton#quiet {background:transparent;border:none;color:#adbdcf;padding:5px 7px;}
QPushButton#quiet:hover {background:#29313e;color:white;}
QPushButton#stars {font-size:18px; padding:0px; background:transparent; border:none; color:#ffcb72;}
QPushButton#play {font-family:"Segoe UI Symbol";font-size:17px;color:#0c2721;background:#64e6c7;border:none;border-radius:20px;min-height:40px;padding:0px;}
QPushButton:disabled {color:#72808d;background:#202833;border-color:#2a323b;}
QCheckBox {spacing:7px;color:#bfcbda;}
QCheckBox::indicator {background:#171c23; border:1px solid #465262; border-radius:4px; width:12px;height:12px;}
QCheckBox::indicator:checked {background:#61dabe;border:2px solid #2a4946;width:10px;height:10px;}
QListWidget {background:transparent;border:none;}
QListWidget::item {padding:7px 9px;color:#aebdcd;border-radius:5px;}
QListWidget::item:selected {color:#71e7ca;background:#1b3937;}
QListWidget::item:hover:!selected {background:#222934;}
QTableView {background:#15181f; alternate-background-color:#181c24; border:none; selection-background-color:#203d3e;selection-color:#e2fff8;}
QTableView::item {padding-left:7px; padding-right:4px; border:0px;}
QTableView::item:hover:!selected {background:#232c37;}
QHeaderView {background:#1c212b;}
QHeaderView::section {background:#1c212b; color:#99a9bc; font-size:12px; padding-left:10px; border:none; border-bottom:1px solid #313945; height:32px;}
QScrollBar:vertical { width:10px; background:transparent; }
QScrollBar:horizontal { height:10px; background:transparent; }
QScrollBar::handle {background:#3b4656; border-radius:4px; min-height:24px; min-width:24px;}
QScrollBar::add-line,QScrollBar::sub-line {height:0;width:0;}
QSlider::groove:horizontal {height:4px; background:#3a4552; border-radius:2px;}
QSlider::sub-page:horizontal {background:#62ceba; border-radius:2px;}
QSlider::handle:horizontal {background:#d5ede9; width:12px; margin:-4px 0; border-radius:6px;}
"""
