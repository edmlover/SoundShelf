import os
import sys
import traceback
import threading
from pathlib import Path
from functools import partial
from PySide6.QtCore import (Qt, QTimer, QThread, QAbstractTableModel, QModelIndex, Signal,
                            QSettings, QLockFile, QUrl)
from PySide6.QtGui import QColor, QShortcut, QKeySequence, QDesktopServices, QFontMetrics, QGuiApplication
from PySide6.QtWidgets import (QApplication,QSizePolicy,QMainWindow,QWidget,QHBoxLayout,QVBoxLayout,QTableView,
    QLabel,QPushButton,QHeaderView,QLineEdit,QCheckBox,QComboBox,QListWidget,QListWidgetItem,
    QSlider,QMenu,QFrame,QFileDialog,QMessageBox,QFormLayout,QDialog,QDialogButtonBox,QAbstractItemView)
from catalog import DATA,FX,MUSIC,SAM,SFX,MATERIALS,connect,register,scan
from audio import Wave,Audio,DragButton,render_wav,drag_files
from analyze import rank_similar,batch_analyze
from style import STYLE,logo

def duration(sec):
    if sec is None: return "—"
    t=round(sec*100)
    return f"{t//6000:02}:{t//100%60:02}.{t%100:02}"

def label(text,role=""):
    w=QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(role)
    return w

def button(text,slot,role=""):
    w=QPushButton(text)
    w.setObjectName(role)
    w.setCursor(Qt.PointingHandCursor)
    w.clicked.connect(lambda:slot())
    return w

def box(parent=None,vertical=False,margin=0,gap=8):
    b=(QVBoxLayout if vertical else QHBoxLayout)(parent)
    b.setContentsMargins(margin,margin,margin,margin)
    b.setSpacing(gap)
    return b

def combo(items,callback=None):
    c=QComboBox()
    c.addItems(items)
    c.setMaxVisibleItems(22)
    if callback: c.currentIndexChanged.connect(callback)
    return c

def clipped(widget,s):
    widget.setText(QFontMetrics(widget.font()).elidedText(s,Qt.ElideRight,max(110,widget.width()-5)))
    widget.setToolTip(s)

class Job(QThread):
    status=Signal(str)
    failed=Signal(str)
    def __init__(self,task):
        super().__init__()
        self.task=task
    def run(self):
        try:
            db=connect()
            try: self.task(db,self.isInterruptionRequested,self.status.emit)
            finally: db.close()
        except Exception as e:
            with (DATA/"errors.log").open("a",encoding="utf8") as f: traceback.print_exc(file=f)
            self.failed.emit(str(e))

class Results(QAbstractTableModel):
    heads=["素材名称","分类","材质","素材包","时长","格式","评分","检测"]
    def __init__(self,db):
        super().__init__()
        self.db=db
        self.rows=[]
        self.total=0
        self.query=""
        self.args=()
    def rowCount(self,parent=QModelIndex()): return 0 if parent.isValid() else len(self.rows)
    def columnCount(self,parent=QModelIndex()): return len(self.heads)
    def headerData(self,i,orient,role):
        if orient==Qt.Horizontal and role==Qt.DisplayRole: return self.heads[i]
    def flags(self,index):
        return super().flags(index)|Qt.ItemIsDragEnabled
    def load(self,where,args,order,rank=False):
        self.beginResetModel()
        join=" JOIN ranked USING(id)" if rank else ""
        sql=f" FROM files{join} WHERE missing=0 AND "+where
        self.total=self.db.execute("SELECT count(*)"+sql,args).fetchone()[0]
        self.query="SELECT files.*"+sql+" ORDER BY "+order+",files.id LIMIT 320 OFFSET ?"
        self.args=args
        self.rows=self.db.execute(self.query,(*args,0)).fetchall()
        self.endResetModel()
    def canFetchMore(self,parent):
        return not parent.isValid() and len(self.rows)<self.total
    def fetchMore(self,parent):
        start=len(self.rows)
        more=self.db.execute(self.query,(*self.args,start)).fetchall()
        if not more:
            self.total=start
            return
        self.beginInsertRows(QModelIndex(),start,start+len(more)-1)
        self.rows.extend(more)
        self.endInsertRows()
    def data(self,index,role):
        if not index.isValid() or index.row()>=len(self.rows): return
        r=self.rows[index.row()]
        col=index.column()
        if role==Qt.ToolTipRole:
            return r["error"] or r["warning"] or r["path"] if col==7 else r["path"]
        if role==Qt.ForegroundRole:
            if col==6 and r["rating"]: return QColor("#ffca73")
            if col==7 and (r["warning"] or r["state"]==-1): return QColor("#f7a277")
            if col==2 and r["material"]!="未定": return QColor("#69dbc4")
            if col>0: return QColor("#acb9cb" if col!=7 or r["state"] else "#707d90")
        if role!=Qt.DisplayRole: return
        if col==0: return r["name"]
        if col==1: return r["category"]
        if col==2: return ("≈ " if r["candidate"] and not (r["fixed"] or r["mat"]) else "")+r["material"]
        if col==3: return r["pack"]
        if col==4: return duration(r["seconds"])
        if col==5: return Path(r["name"]).suffix[1:].upper()
        if col==6: return "★ "+str(r["rating"]) if r["rating"] else "—"
        if col==7: return ["待分析",r["warning"] or "未见异常","读取失败"][r["state"]]

class Table(QTableView):
    def startDrag(self,actions):
        drag_files(self,[self.model().rows[i.row()]["path"] for i in self.selectionModel().selectedRows()])
    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Space:
            self.window().toggle()
        elif Qt.Key_0<=e.key()<=Qt.Key_5:
            self.window().rate(e.key()-Qt.Key_0)
        elif e.key()==Qt.Key_Return:
            self.window().play(True)
        else: super().keyPressEvent(e)

class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.db=connect()
        self.setWindowTitle("SoundShelf   /   本地声音素材库")
        self.setWindowIcon(logo())
        self.setMinimumSize(860,630)
        self.settings=QSettings(str(DATA/"preferences.ini"),QSettings.IniFormat)
        self.resize(1400,850)
        if self.settings.contains("geometry"): self.restoreGeometry(self.settings.value("geometry"))
        self.job=self.current=self.ref=None
        self.view=0
        self.kind=""
        self.root=""
        self.pack=""
        self.rank=False
        self.duration=0.
        self.model=Results(self.db)
        self.audio=Audio()
        self.audio.ready.connect(self.loaded)
        self.audio.ended.connect(self.ended)
        self.audio.error.connect(self.audio_error)
        base=QWidget()
        base.setObjectName("base")
        self.setCentralWidget(base)
        col=box(base,True,gap=0)
        top=box(gap=0)
        col.addLayout(top,1)
        self.side=side=QFrame()
        side.setObjectName("side")
        side.setFixedWidth(222)
        top.addWidget(side)
        left=box(side,True,14,10)
        row=box()
        tile=label("")
        tile.setPixmap(logo().pixmap(32))
        row.addWidget(tile)
        row.addWidget(label("SoundShelf","brand"),1)
        left.addLayout(row)
        left.addSpacing(8)
        left.addWidget(label("资料库","section"))
        self.nav=QListWidget()
        self.nav.setFixedHeight(172)
        left.addWidget(self.nav)
        left.addWidget(label("素材包","section"))
        self.packtext=QLineEdit()
        self.packtext.setPlaceholderText("筛选素材包")
        self.packtext.setClearButtonEnabled(True)
        self.packtext.textChanged.connect(self.filter_packs)
        left.addWidget(self.packtext)
        self.packs=QListWidget()
        self.packs.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.packs.setTextElideMode(Qt.ElideRight)
        left.addWidget(self.packs,1)
        row=box()
        row.addWidget(button("＋ 添加目录",self.add),1)
        row.addWidget(button("管理",self.manage,"quiet"))
        left.addLayout(row)
        body=box(vertical=True,margin=18,gap=12)
        top.addLayout(body,1)
        row=box()
        self.search=QLineEdit()
        self.search.setObjectName("search")
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("搜索文件名、分类、材质、路径或标签    ·    Ctrl + F")
        self.debounce=QTimer(self,singleShot=True,interval=260)
        self.debounce.timeout.connect(self.reload)
        self.search.textChanged.connect(lambda:self.debounce.start())
        self.search.returnPressed.connect(self.focus_table)
        row.addWidget(self.search,1)
        self.pin=button("置顶",self.pin_window)
        self.pin.setCheckable(True)
        self.pin.setToolTip("保持在 DAW 上方，缩窄窗口可隐藏侧栏")
        row.addWidget(self.pin)
        self.analyze_btn=button("分析素材",self.analyze_menu,"primary")
        row.addWidget(self.analyze_btn)
        body.addLayout(row)
        row=box()
        self.cat=combo(["全部分类"],self.reload)
        self.mat=combo(["全部材质"],self.reload)
        self.state=combo(["全部状态","已分析","检测未见异常","需检查","待分析","读取失败"],self.reload)
        self.sort=combo(["已分析优先","文件名","评分优先","时长从短到长","最近修改","我的偏好"],self.sort_changed)
        for w in (self.cat,self.mat,self.state,self.sort):
            row.addWidget(w)
        row.addWidget(button("重置",self.reset,"quiet"))
        row.addStretch()
        self.count=label("","hint")
        row.addWidget(self.count)
        body.addLayout(row)
        self.banner=button("",self.end_similar,"quiet")
        self.banner.hide()
        body.addWidget(self.banner)
        table=self.table=Table()
        table.setModel(self.model)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setDragEnabled(True)
        table.setDragDropMode(QAbstractItemView.DragOnly)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.setTextElideMode(Qt.ElideRight)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(37)
        header=table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignVCenter|Qt.AlignLeft)
        header.setSectionResizeMode(0,QHeaderView.Stretch)
        header.setMinimumSectionSize(48)
        for i,width in enumerate([0,94,90,184,92,72,65,106]):
            if i: table.setColumnWidth(i,width)
        table.selectionModel().currentRowChanged.connect(self.select)
        table.doubleClicked.connect(lambda *_:self.play(True))
        table.setContextMenuPolicy(Qt.CustomContextMenu)
        table.customContextMenuRequested.connect(self.context_menu)
        body.addWidget(table,1)
        row=box()
        self.status=label("","hint")
        self.status.setMinimumWidth(100)
        row.addWidget(self.status,1)
        self.progress=label("","green")
        row.addWidget(self.progress)
        self.cancel=button("停止",self.stop_job,"quiet")
        self.cancel.hide()
        row.addWidget(self.cancel)
        body.addLayout(row)
        deck=QFrame()
        deck.setObjectName("deck")
        col.addWidget(deck)
        bottom=box(deck,True,16,8)
        row=box()
        self.title=label("选择素材","title")
        self.title.setMinimumWidth(100)
        self.title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        row.addWidget(self.title,1)
        self.stars=[]
        for i in range(1,6):
            w=button("☆",partial(self.rate,i),"stars")
            w.setFixedWidth(20)
            w.setToolTip(f"{i} 星 · 再点取消")
            row.addWidget(w)
            self.stars.append(w)
        row.addSpacing(10)
        row.addWidget(button("编辑标签",self.edit))
        row.addWidget(button("找相似",self.similar))
        self.convert=QCheckBox("转 WAV")
        self.convert.setToolTip("勾选后从右侧按钮拖出 32 位浮点 WAV，列表始终拖出原件")
        row.addWidget(self.convert)
        self.drag=DragButton(self.prepare)
        self.drag.setObjectName("primary")
        self.drag.setToolTip("按住拖到 DAW，选中波形时导出片段")
        row.addWidget(self.drag)
        bottom.addLayout(row)
        self.info=label("","hint")
        self.info.setMinimumWidth(0)
        self.info.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        bottom.addWidget(self.info)
        self.wave=Wave()
        self.wave.setFixedHeight(115)
        bottom.addWidget(self.wave)
        self.wave.seek.connect(self.seek)
        self.wave.changed.connect(self.region_changed)
        row=box(gap=12)
        self.playbtn=button("▶",self.toggle,"play")
        self.playbtn.setFixedSize(40,40)
        row.addWidget(self.playbtn)
        self.clock=label("00:00.00  /  00:00.00","time")
        row.addWidget(self.clock)
        self.loop=QCheckBox("循环")
        self.loop.toggled.connect(lambda v:setattr(self.audio,"loop",v))
        self.auto=QCheckBox("自动试听")
        self.auto.setChecked(self.settings.value("auto",False,type=bool))
        row.addWidget(self.loop)
        row.addWidget(self.auto)
        self.help=label("空格 播放    ↑ ↓ 切换    0–5 评分    拖选截取","hint")
        row.addStretch()
        row.addWidget(self.help)
        row.addStretch()
        row.addWidget(label("音量","hint"))
        self.volume=QSlider(Qt.Horizontal)
        self.volume.setRange(0,100)
        self.volume.setFixedWidth(105)
        self.volume.valueChanged.connect(lambda x:setattr(self.audio,"gain",x/100))
        self.volume.setValue(self.settings.value("gain",55,type=int))
        row.addWidget(self.volume)
        bottom.addLayout(row)
        self.nav.currentRowChanged.connect(self.nav_changed)
        self.packs.currentRowChanged.connect(self.pack_changed)
        QShortcut(QKeySequence("Ctrl+F"),self,activated=self.search.setFocus)
        QShortcut(QKeySequence("Ctrl+L"),self,activated=self.similar)
        QShortcut(QKeySequence("Escape"),self,activated=self.escape)
        self.timer=QTimer(self,interval=33)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.sidebar()
        self.reload()
        self.table.setFocus()


    def sidebar(self):
        self.nav.blockSignals(True)
        self.nav.clear()
        stats=self.db.execute("""SELECT count(*),sum(kind=?),sum(kind=?),sum(rating>=4),
              sum(state=1),sum(state=-1),sum(size) FROM files WHERE missing=0""",(FX,MUSIC)).fetchone()
        counts=[n or 0 for n in stats]
        for s,n in zip(["全部素材","游戏音效","音乐采样","我的精选","已听音分析"],counts):
            self.nav.addItem(f"{s}     {n:,}")
        self.nav.setCurrentRow(self.view)
        self.nav.blockSignals(False)
        self.progress.setText(f"已分析  {counts[4]:,} / {counts[0]:,}")
        self.status.setText(f"本地索引   ·   {counts[6]/1e9:,.1f} GB    ·    4–5 星加入精选")
        self.status.setToolTip(str(DATA))
        self.refresh_packs()
        for w,key,prompt in [(self.cat,"category","全部分类"),(self.mat,"material","全部材质")]:
            value=w.currentText()
            w.blockSignals(True)
            w.clear()
            w.addItem(prompt)
            w.addItems([r[0] for r in self.db.execute(f"SELECT DISTINCT {key} FROM files WHERE missing=0 ORDER BY 1")])
            w.setCurrentIndex(max(0,w.findText(value)))
            w.blockSignals(False)

    def refresh_packs(self):
        self.packs.blockSignals(True)
        self.packs.clear()
        self.packs.addItem("全部素材包")
        idx=0
        clause,args=self.nav_filter()
        for root,pack,n in self.db.execute("SELECT root,pack,count(*) FROM files WHERE missing=0 AND "+clause+" GROUP BY root,pack ORDER BY pack COLLATE NOCASE",args):
            item=QListWidgetItem(pack)
            item.setToolTip(f"{pack}   ·   {n:,} 条\n{root}")
            item.setData(Qt.UserRole,(root,pack))
            self.packs.addItem(item)
            if (root,pack)==(self.root,self.pack): idx=self.packs.count()-1
        self.packs.setCurrentRow(idx)
        if not idx: self.root=self.pack=""
        self.packs.blockSignals(False)
        self.filter_packs(self.packtext.text())

    def filter_packs(self,s):
        for i in range(1,self.packs.count()):
            item=self.packs.item(i)
            item.setHidden(s.lower() not in item.text().lower())

    def nav_filter(self):
        return [("1",[]),("kind=?",[FX]),("kind=?",[MUSIC]),("rating>=4",[]),("state=1",[])][self.view]

    def nav_changed(self,i):
        if i<0: return
        self.view=i
        self.pack=self.root=""
        self.packtext.clear()
        self.refresh_packs()
        self.reload()

    def pack_changed(self,i):
        if i<0: return
        self.root,self.pack=self.packs.item(i).data(Qt.UserRole) or ("","")
        self.reload()

    def focus_table(self):
        self.debounce.stop()
        self.reload()
        self.table.setFocus()
        if self.auto.isChecked(): self.play(True)

    def sort_changed(self,i):
        self.ref=None
        self.banner.hide()
        if i==5:
            try: rank_similar(self.db)
            except ValueError as e:
                self.warn(str(e))
                self.sort.setCurrentIndex(0)
                return
        self.reload()

    def reload(self,*_):
        self.debounce.stop()
        nav,args=self.nav_filter()
        clauses=[nav]
        if self.pack:
            clauses+=["root=?","pack=?"]
            args.extend([self.root,self.pack])
        for w,key in [(self.cat,"category"),(self.mat,"material")]:
            if w.currentIndex()>0:
                clauses.append(key+"=?")
                args.append(w.currentText())
        clauses.append(["1","state=1","(state=1 AND warning='')","(warning!='' OR state=-1)","state=0","state=-1"][self.state.currentIndex()])
        for term in self.search.text().split():
            clauses.append("instr(lower(path||' '||category||' '||material||' '||tags), lower(?))>0")
            args.append(term)
        sort=self.sort.currentIndex()
        order=["state DESC, (mat IN ('玻璃','木头','石头')) DESC,name COLLATE NOCASE","name COLLATE NOCASE","rating DESC,state DESC",
               "seconds IS NULL,seconds","stamp DESC","score DESC"][sort]
        if self.ref is not None:
            clauses.append("files.id!=?")
            args.append(self.ref)
            order="score DESC"
        self.model.load(" AND ".join(clauses),args,order,self.ref is not None or sort==5)
        self.count.setText(f"{self.model.total:,} 条")
        self.table.scrollToTop()
        self.quiet=True
        if self.model.rows:
            self.table.selectRow(0)
        else:
            self.audio.stop()
            self.current=None
            self.audio.track=""
            self.audio.position=self.duration=self.wave.duration=0.
            self.wave.region=self.wave.bars=None
            self.title.setText("没有匹配的素材" if self.db.execute("SELECT 1 FROM roots").fetchone() else "从左下角添加素材目录")
            self.info.setText("")
            self.region_changed()
            self.draw_stars()
            self.wave.update()
        self.quiet=False

    def reset(self):
        self.ref=None
        self.banner.hide()
        self.view=0
        self.root=self.pack=""
        self.search.clear()
        self.packtext.clear()
        for c in (self.cat,self.mat,self.sort,self.state):
            c.blockSignals(True)
            c.setCurrentIndex(0)
            c.blockSignals(False)
        self.sidebar()
        self.reload()

    def select(self,index,prev):
        if not index.isValid(): return
        self.current=self.model.rows[index.row()]
        r=self.current
        self.audio.load(r["path"])
        self.duration=self.wave.duration=r["seconds"] or 0.
        self.wave.region=self.wave.bars=None
        self.wave.position=0.
        self.wave.update()
        self.region_changed()
        self.draw_stars()
        self.details()
        if not self.quiet and self.auto.isChecked(): self.play(True)

    def details(self,meta=None):
        r=self.current
        if r is None: return
        clipped(self.title,r["name"])
        self.title.setToolTip(r["path"])
        technical=[]
        if meta or r["rate"]:
            rate,ch,fmt=meta if meta else (r["rate"],r["channels"],r["encoding"])
            technical.extend([f"{rate/1000:g} kHz",fmt.replace("PCM_","")+" bit" if fmt.startswith("PCM_") else fmt,
                              {1:"单声道",2:"立体声"}.get(ch,f"{ch} 声道")])
        if r["peak"] is not None: technical.append(f"{r['peak']:.1f} dBFS")
        if r["warning"]: technical.append(r["warning"])
        if r["error"]: technical.append(r["error"])
        if r["fixed"]: technical.append("手动材质 "+r["fixed"])
        elif r["mat"]: technical.append("命名材质 "+r["mat"])
        if r["alt"]: technical.append("听音候选 "+r["alt"])
        if r["guess"]: technical.append("听音分类 "+r["guess"])
        if r["tags"]: technical.append(r["tags"])
        if not r["state"]: technical.append("待分析")
        clipped(self.info,"   ·   ".join(technical))

    def loaded(self,path,data):
        if not self.current or path!=self.audio.track: return
        info,bars=data
        self.duration=self.wave.duration=info[0]
        self.wave.bars=bars
        self.details(info[1:])
        self.wave.update()

    def audio_error(self,path,msg):
        if path==self.audio.track:
            clipped(self.info,"无法读取或试听  "+msg)

    def tick(self):
        pos=self.audio.position
        if self.wave.position!=pos:
            self.wave.position=pos
            self.wave.update()
        self.clock.setText(duration(self.duration*pos)+"  /  "+duration(self.duration))
        self.playbtn.setText("Ⅱ" if self.audio.playing else "▶")

    def play(self,restart=False):
        if not self.current: return
        a,b=self.wave.region or (0.,1.)
        pos=self.audio.position
        self.audio.play(a if restart or pos>=b or pos<a else pos,b,a)

    def toggle(self):
        if self.audio.playing: self.audio.stop()
        else: self.play()
        self.table.setFocus()

    def ended(self,token):
        if self.audio.token==token:
            self.audio.stop()
            self.audio.position=self.wave.region[0] if self.wave.region else 0.

    def seek(self,pos):
        self.audio.position=pos
        if self.audio.playing: self.play()
        self.table.setFocus()

    def region_changed(self):
        region=self.wave.region
        self.drag.setText("⠿   拖出片段" if region else "⠿   拖到 DAW")
        self.help.setText(f"选区 {duration((region[1]-region[0])*self.duration)}    Esc 清除" if region else "空格 播放    ↑ ↓ 切换    0–5 评分    拖选截取")

    def escape(self):
        if self.wave.region:
            self.wave.region=None
            self.wave.update()
            self.region_changed()
            self.audio.stop()
        elif self.ref is not None: self.end_similar()
        else:
            self.audio.stop()
            self.table.setFocus()

    def prepare(self):
        if not self.current: return []
        path=self.current["path"]
        if self.convert.isChecked() or self.wave.region:
            try: return [render_wav(path,*(self.wave.region or (0,1)))]
            except Exception as e:
                self.warn(str(e))
                return []
        return [path]

    def draw_stars(self):
        stars=self.current["rating"] if self.current else 0
        for n,w in enumerate(self.stars): w.setText("★" if n<stars else "☆")

    def patch(self,sql,args):
        fid=self.current["id"]
        with self.db:
            self.db.execute("UPDATE files SET "+sql+" WHERE id=?",(*args,fid))
        self.current=self.db.execute("SELECT * FROM files WHERE id=?",(fid,)).fetchone()
        i=self.table.currentIndex().row()
        self.model.rows[i]=self.current
        self.model.dataChanged.emit(self.model.index(i,0),self.model.index(i,7))
        self.draw_stars()
        self.details()
        self.table.setFocus()

    def rate(self,n):
        if self.current:
            self.patch("rating=?", [0 if self.current["rating"]==n else n])
            likes=self.db.execute("SELECT count(*) FROM files WHERE rating>=4 AND missing=0").fetchone()[0]
            self.nav.item(3).setText(f"我的精选     {likes:,}")
            if self.view==3 and self.current["rating"]<4: self.reload()

    def edit(self):
        if not self.current: return
        r=self.current
        d=QDialog(self)
        d.setWindowTitle("编辑本地标签")
        lay=QFormLayout(d)
        lay.addRow(label("只改本地索引，留空恢复自动结果","hint"))
        cat=combo(["",*(SFX if r["kind"]==FX else SAM)])
        mat=combo(["",*MATERIALS,"未定"])
        for c,field,default in [(cat,"custom","category"),(mat,"fixed","material")]:
            c.setEditable(True)
            c.setCurrentText(r[field])
            c.lineEdit().setPlaceholderText(r[default])
        tags=QLineEdit(r["tags"])
        tags.setPlaceholderText("如 干净 近场 可叠层")
        lay.addRow("分类",cat)
        lay.addRow("材质",mat)
        lay.addRow("个人标签",tags)
        actions=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        actions.accepted.connect(d.accept)
        actions.rejected.connect(d.reject)
        lay.addRow(actions)
        if d.exec():
            self.patch("custom=?,fixed=?,tags=?",[c.currentText().strip() for c in (cat,mat)]+[tags.text().strip()])
            self.sidebar()

    def similar(self):
        if self.current is None: return
        fid=self.current["id"]
        name=self.current["name"]
        try: rank_similar(self.db,fid)
        except ValueError as e:
            self.warn(str(e))
            return
        self.sort.blockSignals(True)
        self.sort.setCurrentIndex(0)
        self.sort.blockSignals(False)
        self.banner.setText("按声音相似度排列  ·  "+name[:55]+"     ×  退出")
        self.banner.show()
        self.ref=fid
        self.reload()

    def end_similar(self):
        self.ref=None
        self.banner.hide()
        self.reload()

    def context_menu(self,p):
        if not self.current: return
        menu=QMenu(self)
        menu.addAction("找相似声音      Ctrl + L",self.similar)
        menu.addAction("编辑本地标签",self.edit)
        menu.addAction("分析所选",self.selected_job)
        menu.addAction("复制路径",lambda:QGuiApplication.clipboard().setText(self.current["path"]))
        menu.addAction("打开所在文件夹",lambda:self.open_path(Path(self.current["path"]).parent))
        menu.exec(self.table.viewport().mapToGlobal(p))


    def pin_window(self):
        self.setWindowFlag(Qt.WindowStaysOnTopHint,self.pin.isChecked())
        self.show()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"side"):
            self.side.setVisible(self.width()>=1070)
        if hasattr(self,"help"):
            self.help.setVisible(self.width()>=1030)
        if hasattr(self,"table"):
            self.table.setColumnHidden(3,self.width()<1160)
            self.table.setColumnHidden(5,self.width()<1100)
        if hasattr(self,"info") and self.current:
            QTimer.singleShot(0,self.details)

    def warn(self,s): QMessageBox.information(self,"SoundShelf",s)
    def open_path(self,path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def add(self):
        if self.job: return
        path=QFileDialog.getExistingDirectory(self,"选择音频素材目录")
        if not path: return
        d=QDialog(self)
        d.setWindowTitle("添加素材库")
        form=QFormLayout(d)
        form.addRow(label(path,"hint"))
        kind=combo([FX,MUSIC])
        depth=combo(["此目录就是一个素材包","下一级文件夹是素材包","下两级文件夹是素材包","下三级文件夹是素材包"])
        depth.setCurrentIndex(1)
        form.addRow("用途",kind)
        form.addRow("分组",depth)
        actions=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        actions.accepted.connect(d.accept)
        actions.rejected.connect(d.reject)
        form.addRow(actions)
        if d.exec():
            k,n=kind.currentText(),depth.currentIndex()
            try: path=register(self.db,path,k,n)
            except ValueError as e:
                self.warn(str(e))
                return
            self.start_job(lambda db,stop,emit:scan(db,path,k,n,stop,emit),refresh=True)

    def manage(self):
        menu=QMenu(self)
        menu.addAction("增量刷新所有目录",self.rescan)
        menu.addAction("打开索引和片段目录",lambda:self.open_path(DATA))
        for path,kind,depth in self.db.execute("SELECT * FROM roots"):
            sub=menu.addMenu(f"{kind}    {path}")
            sub.addAction("打开目录",partial(self.open_path,path))
            sub.addAction("移出索引…",partial(self.forget,path))
        menu.exec(self.cursor().pos())

    def forget(self,path):
        if self.job: return
        if QMessageBox.question(self,"移出索引",f"移出 {path} 及其本地评分和标签？原始文件会保留。")!=QMessageBox.Yes: return
        with self.db:
            self.db.execute("DELETE FROM vectors WHERE id IN (SELECT id FROM files WHERE root=?)",(path,))
            self.db.execute("DELETE FROM files WHERE root=?",(path,))
            self.db.execute("DELETE FROM roots WHERE path=?",(path,))
        self.reset()

    def rescan(self):
        def task(db,stop,emit):
            for path,k,n in db.execute("SELECT * FROM roots").fetchall():
                if stop(): break
                if os.path.isdir(path): scan(db,path,k,n,stop,emit)
                else: emit("已跳过离线目录 "+path)
        self.start_job(task,refresh=True)

    def analyze_menu(self):
        if self.job: return
        menu=QMenu(self)
        menu.addAction("分析当前选中素材",self.selected_job)
        menu.addAction("分析筛选结果中待分析的素材",self.filtered_job)
        menu.addAction("继续全库分析",lambda:self.start_job(lambda db,stop,emit:batch_analyze(db,None,stop,emit)))
        menu.exec(self.analyze_btn.mapToGlobal(self.analyze_btn.rect().bottomLeft()))

    def filtered_job(self):
        sql=self.model.query.split(" ORDER BY ")[0].replace("SELECT files.*","SELECT files.id")
        subset=[r[0] for r in self.db.execute(sql+" AND state=0",self.model.args)]
        if not subset:
            self.warn("筛选范围内没有待分析的素材")
            return
        self.start_job(lambda db,stop,emit:batch_analyze(db,subset,stop,emit))

    def selected_job(self):
        ids=[self.model.rows[i.row()]["id"] for i in self.table.selectionModel().selectedRows()]
        if ids: self.start_job(lambda db,stop,emit:batch_analyze(db,ids,stop,emit))

    def start_job(self,task,refresh=False):
        if self.job: return
        self.refresh_after=refresh
        self.analyze_btn.setEnabled(False)
        self.cancel.show()
        self.progress.setText("正在准备…")
        self.job=Job(task)
        self.job.status.connect(self.progress.setText)
        self.job.failed.connect(self.warn)
        self.job.finished.connect(self.finish_job)
        self.job.start()

    def stop_job(self):
        if self.job:
            self.job.requestInterruption()
            self.progress.setText("正在保存进度…")

    def finish_job(self):
        self.job.deleteLater()
        self.job=None
        self.cancel.hide()
        self.analyze_btn.setEnabled(True)
        self.sidebar()
        if self.sort.currentIndex()==5:
            self.sort_changed(5)
        elif not self.refresh_after and self.current and self.model.rows:
            # Leave an active audition untouched when a background task completes.
            ids=[r["id"] for r in self.model.rows]
            updated={}
            for start in range(0,len(ids),320):
                part=ids[start:start+320]
                for row in self.db.execute("SELECT * FROM files WHERE id IN ("+",".join("?"*len(part))+")",part):
                    updated[row["id"]]=row
            self.model.rows=[updated.get(r["id"],r) for r in self.model.rows]
            self.current=updated.get(self.current["id"],self.current)
            self.model.dataChanged.emit(self.model.index(0,0),self.model.index(len(ids)-1,7))
            self.details()
            self.status.setText("已保存进度    ·    重新搜索或重置以更新排序与范围")
        else: self.reload()

    def closeEvent(self,e):
        self.audio.stop()
        self.audio.track=""
        if self.job and self.job.isRunning():
            self.job.requestInterruption()
            e.ignore()
            self.job.finished.connect(self.close)
            return
        self.settings.setValue("auto",self.auto.isChecked())
        self.settings.setValue("gain",self.volume.value())
        self.settings.setValue("geometry",self.saveGeometry())
        self.db.close()
        e.accept()

if __name__=="__main__":
    DATA.mkdir(parents=True,exist_ok=True)
    app=QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    lock=QLockFile(str(DATA/"app.lock"))
    if not lock.tryLock(100):
        QMessageBox.information(None,"SoundShelf","素材库已经打开，请切换到已有窗口。")
        sys.exit(0)
    def record_error(kind,error,tb):
        with (DATA/"errors.log").open("a",encoding="utf8") as f:
            traceback.print_exception(kind,error,tb,file=f)
        if sys.stderr: traceback.print_exception(kind,error,tb)
    sys.excepthook=record_error
    if "--verify" in sys.argv:
        from analyze import Encoder, read_audio
        import sounddevice
        engine=Encoder()
        check=connect()
        row=check.execute("SELECT path FROM files WHERE state=1 AND missing=0 ORDER BY size LIMIT 1").fetchone()
        if row:
            _,wave=read_audio(row[0])
            if wave is not None: assert engine.encode(wave).shape==(512,)
        check.close()
        (DATA/"verified.txt").write_text("ONNX, audio decode, output devices " + str(len(sounddevice.query_devices())),encoding="utf8")
    w=Window()
    w.show()
    if "--snapshot" in sys.argv:
        def capture():
            w.grab().toImage().scaledToWidth(1400,Qt.SmoothTransformation).save(str(DATA/"preview.png"))
            w.close()
        QTimer.singleShot(2800,capture)
    result=app.exec()
    lock.unlock()
    sys.exit(result)

