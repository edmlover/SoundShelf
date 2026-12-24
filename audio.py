"""Playback is streamed. Dragging originals never writes to the source tree."""
import hashlib
import os
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
import soxr
from PySide6.QtCore import QObject, Signal, Qt, QMimeData, QUrl, QPointF
from PySide6.QtGui import QColor, QDrag, QPainter, QPen, QPainterPath
from PySide6.QtWidgets import QWidget, QPushButton

from soundcore import Transport, overview, render_wav

def drag_files(source, paths):
    urls=[QUrl.fromLocalFile(str(p)) for p in paths if os.path.isfile(p)]
    if not urls: return
    mime=QMimeData()
    mime.setUrls(urls)
    d=QDrag(source)
    d.setMimeData(mime)
    d.exec(Qt.CopyAction)

class DragButton(QPushButton):
    def __init__(self,prepare):
        super().__init__("⠿   拖到 DAW")
        self.prepare=prepare
        self.setCursor(Qt.OpenHandCursor)
    def mousePressEvent(self,e):
        self.origin=e.position()
        super().mousePressEvent(e)
    def mouseMoveEvent(self,e):
        if e.buttons() & Qt.LeftButton and self.isDown() and (e.position()-self.origin).manhattanLength()>5:
            self.setDown(False)
            drag_files(self,self.prepare())

class Audio(QObject,Transport):
    ready=Signal(str,object)
    error=Signal(str,str)
    ended=Signal(int)
    def __init__(self):
        super().__init__()
        Transport.__init__(self)
        self.on_error=self.error.emit
        self.on_end=self.ended.emit
    def load(self,path):
        self.stop()
        self.track=path
        self.position=0.
        def task():
            try:
                result=overview(path,lambda:path!=self.track)
                if result: self.ready.emit(path,result)
            except Exception as e: self.error.emit(path,str(e))
        threading.Thread(target=task,daemon=True).start()
class Wave(QWidget):
    changed=Signal()
    seek=Signal(float)
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(98)
        self.setCursor(Qt.CrossCursor)
        self.bars=None
        self.duration=0
        self.position=0
        self.region=None
        self.origin=None
        self.setToolTip("点击定位，拖动选择片段，双击清除选区")
    def xval(self,e):
        return max(0,min(1,e.position().x()/max(1,self.width())))
    def mousePressEvent(self,e):
        if self.duration: self.origin=self.xval(e)
    def mouseMoveEvent(self,e):
        if self.origin is not None:
            self.region=sorted((self.origin,self.xval(e)))
            self.update()
    def mouseReleaseEvent(self,e):
        if self.origin is None: return
        pos=self.xval(e)
        if abs(pos-self.origin)*self.width()<4:
            self.region=None
        else:
            self.region=sorted((self.origin,pos))
            pos=self.region[0]
        self.origin=None
        self.changed.emit()
        self.seek.emit(pos)
        self.update()
    def mouseDoubleClickEvent(self,e):
        self.origin=self.region=None
        self.changed.emit()
        self.update()
    def paintEvent(self,e):
        p=QPainter(self)
        w,h=self.width(),self.height()
        p.fillRect(self.rect(),QColor("#11151b"))
        mid=(h-20)//2+18
        tick=10 if w>=800 else 5
        p.setFont(self.font())
        for i in range(tick):
            x=int(i*w/tick)
            p.setPen(QColor("#242b35"))
            p.drawLine(x,18,x,h)
            if self.duration:
                p.setPen(QColor("#818e9f"))
                sec=i*self.duration/tick
                p.drawText(x+4,14,f"{sec:.2f}" if self.duration<10 else f"{int(sec)//60}:{int(sec)%60:02}")
        if self.region:
            a,b=self.region
            p.fillRect(int(a*w),0,int((b-a)*w),h,QColor(66,224,188,45))
            p.setPen(QColor("#65e4c1"))
            for t in (a,b): p.drawLine(int(t*w),0,int(t*w),h)
        if self.bars is not None:
            y=self.bars
            scale=(h-29)*.5/max(.00001,float(y.max()))
            n=max(1,w//3)
            high=np.maximum.reduceat(y,np.minimum(len(y)-1,(np.arange(n)*len(y)//n)))
            for i,value in enumerate(high):
                x=i*3+1
                dy=max(1,int(value*scale))
                color="#6aecd0" if x<=self.position*w else "#4aa997"
                if self.region and not self.region[0]*w<=x<=self.region[1]*w: color="#46616a"
                p.setPen(QPen(QColor(color),2))
                p.drawLine(x,mid-dy,x,mid+dy)
            p.setPen(QColor("#f7f9ff"))
            p.drawLine(int(self.position*w),0,int(self.position*w),h)
        else:
            p.setPen(QColor("#7d8b9d"))
            p.drawText(self.rect(),Qt.AlignCenter,"选择素材以查看波形" if not self.duration else "正在读取波形…")
        p.end()
