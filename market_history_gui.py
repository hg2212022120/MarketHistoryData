"""Tkinter front end / Tkinter 图形界面。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText

from index_catalog import BASE, BASE_IDS, PRESETS, ORIGINAL_PRESETS, CATEGORIES, category, ordered_items, index_key, valid_code

from overseas_catalog import PRESETS as OVERSEAS_PRESETS, PROVIDERS, BASE_SYMBOLS
from gui_i18n import translate

ROOT = Path(__file__).resolve().parent
COUNTRIES = {'China':'中国', 'USA':'美国', 'Japan':'日本'}
MODES = {'全历史联网采集':'--full-refresh', '联网增量更新':'--refresh', '断点续传':'--resume', '仅本地导出':'--offline'}


class MarketApp:
    def __init__(self, root):
        self.root = root
        root.title('MarketHistory V1.0 | 金融数据采集')
        root.geometry('1100x790')
        root.minsize(850, 620)
        self.language = tk.StringVar(value="中文")
        self.language_code = "zh"
        self.localized = []
        self.localized_combos = []
        self.translating = False
        self.status_key = "就绪"
        self.status_values = {}
        self.items = {}
        self.selected = set()
        self.events = queue.Queue()
        self.process = None
        self.catalog_busy = False
        self.stop_file = None
        self.selection_file = None
        self.closing = False
        self.catalog_path = ROOT / 'eastmoney_index_catalog_cache.json'  # compatible legacy filename / 兼容旧文件名
        self.out = tk.StringVar(value=str(ROOT / 'MarketHistory'))
        self.mode = tk.StringVar(value='全历史联网采集')
        self.market = tk.StringVar(value='全部市场')
        self.search = tk.StringVar()
        self.category = tk.StringVar(value='全部类别')
        self.status = tk.StringVar(value='就绪')
        self.count = tk.StringVar()
        self.engine = tk.StringVar(value='direct')
        for market, names in BASE.items():
            for name in names:
                source = ('东方财富' if market == 'China' and (name in BASE_IDS.values() or name == '10年国债收益率') else 'FRED / BIS' if name == 'CPI月度' else 'FRED' if '汇率' in name or (market == 'USA' and '国债' in name) else '日本财务省' if '国债' in name else 'Yahoo Japan' if name == 'TOPIX' else 'Yahoo / FRED')
                code = next((k for k,v in BASE_IDS.items() if v == name), '') if market == 'China' else next((c for (p,c),n in BASE_SYMBOLS.items() if PROVIDERS[p][0]==market and n==name),'')
                self.items[(market, name)] = (name, code, source, None)
        for code, name in PRESETS.items():
            self.add_index('EM', code, name)
        for (provider,code),(name,_) in OVERSEAS_PRESETS.items():
            self.add_index(provider, code, name)
        # Always begin with an empty selection, including cached catalog entries.
        # 每次启动均不勾选任何项目，包括缓存目录中的项目。
        self.load_local_catalog()
        self.build()
        self.render()
        root.after(100, self.poll)
        root.protocol('WM_DELETE_WINDOW', self.close)

    def add_index(self, provider, code, name):
        code=valid_code(provider,code)
        market, source = ('China','东方财富') if provider=='EM' else PROVIDERS[provider]
        key = (market, index_key(provider, code))
        if key not in self.items:
            if provider=='YFUS' and code in ('^IXIC','^VIX','^VXN'): source+=' / FRED'
            self.items[key] = (name, code, source, (provider, code, name))
        return key

    def load_local_catalog(self):
        try:
            rows = json.loads(self.catalog_path.read_text(encoding='utf-8'))
            for provider, code, name in rows:
                try: self.add_index(provider, code, name)
                except ValueError: continue
        except (OSError, ValueError, TypeError):
            pass

    def build(self):
        style = ttk.Style(self.root)
        if 'vista' in style.theme_names():
            style.theme_use('vista')
        style.configure('Treeview', rowheight=26)
        frame = ttk.Frame(self.root, padding=16)
        frame.pack(fill='both', expand=True)
        titlebar = ttk.Frame(frame)
        titlebar.pack(fill='x')
        ttk.Label(titlebar, text='MarketHistory', font=('Segoe UI', 22, 'bold')).pack(side='left')
        language_box = ttk.Combobox(titlebar, textvariable=self.language, values=['中文', 'English'], state='readonly', width=10)
        language_box.pack(side='right')
        self.label(titlebar, text='语言').pack(side='right', padx=6)
        language_box.bind('<<ComboboxSelected>>', self.change_language)
        self.label(frame, text='V1.0  |  自选金融数据 · 日线指数 / 汇率 / 国债 · 月度 CPI').pack(anchor='w', pady=(0,12))
        controls = self.label_frame(frame, text='采集设置', padding=8)
        controls.pack(fill='x')
        self.label(controls, text='运行模式').grid(row=0,column=0,sticky='w')
        self.combo(controls,textvariable=self.mode,values=list(MODES),state='readonly',width=24).grid(row=0,column=1,sticky='w',padx=6)
        self.label(controls,text='东方财富引擎').grid(row=0,column=2,sticky='e',padx=(12,0))
        ttk.Combobox(controls,textvariable=self.engine,values=['direct','efinance'],state='readonly',width=12).grid(row=0,column=3,sticky='w',padx=6)
        self.label(controls,text='输出目录').grid(row=1,column=0,sticky='w',pady=(8,0))
        ttk.Entry(controls,textvariable=self.out).grid(row=1,column=1,columnspan=3,sticky='ew',padx=6,pady=(8,0))
        controls.columnconfigure(3,weight=1)
        self.button(controls,text='选择目录',command=self.choose_dir).grid(row=1,column=4,pady=(8,0))
        self.button(controls,text='打开目录',command=self.open_dir).grid(row=1,column=5,padx=(6,0),pady=(8,0))
        filters = ttk.Frame(frame)
        filters.pack(fill='x',pady=(12,5))
        self.combo(filters,textvariable=self.market,values=['全部市场',*COUNTRIES.values()],state='readonly',width=15).pack(side='left')
        self.label(filters,text='搜索').pack(side='left',padx=(10,4))
        ttk.Entry(filters,textvariable=self.search,width=20).pack(side='left')
        self.button(filters,text='勾选可见',command=lambda:self.set_visible(True)).pack(side='left',padx=(8,3))
        self.button(filters,text='取消可见',command=lambda:self.set_visible(False)).pack(side='left',padx=3)
        self.combo(filters,textvariable=self.category,values=['全部类别',*CATEGORIES],state='readonly',width=18).pack(side='left',padx=5)
        self.category.trace_add('write',lambda *_: self.render())
        self.market.trace_add('write',lambda *_: self.render())
        self.search.trace_add('write',lambda *_: self.render())
        area = ttk.Frame(frame)
        area.pack(fill='both',expand=True)
        self.tree = ttk.Treeview(area,columns=('checked','market','category','name','code','source'),show='headings',selectmode='extended',height=10)
        self.headings = {}
        for col,title,width in [('checked','选择',60),('market','市场',105),('category','类别',135),('name','数据名称',260),('code','代码',115),('source','数据来源',140)]:
            self.headings[col] = title
            self.tree.heading(col,text=title)
            self.tree.column(col,width=width,anchor='w' if col=='name' else 'center',stretch=col in ('name','source'))
        scroll = ttk.Scrollbar(area,orient='vertical',command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side='left',fill='both',expand=True)
        scroll.pack(side='right',fill='y')
        self.tree.bind('<ButtonRelease-1>', self.click)
        self.tree.bind('<space>', self.toggle_selected)
        self.tree.bind('<Double-1>', self.double_click)
        manual = ttk.Frame(frame)
        manual.pack(fill='x',pady=6)
        self.provider = tk.StringVar(value='EM')
        self.code = tk.StringVar()
        self.name = tk.StringVar()
        self.label(manual,text='手动加入行情ID').pack(side='left')
        ttk.Combobox(manual,textvariable=self.provider,values=['EM','YFUS','YFJP','YJP'],state='readonly',width=7).pack(side='left',padx=5)
        ttk.Entry(manual,textvariable=self.code,width=12).pack(side='left')
        self.label(manual,text='名称').pack(side='left',padx=(8,4))
        ttk.Entry(manual,textvariable=self.name,width=24).pack(side='left')
        self.button(manual,text='加入并勾选',command=self.add_manual).pack(side='left',padx=5)
        ttk.Label(manual,textvariable=self.count).pack(side='right')
        self.label(frame,text='单击选择列 / 双击数据行 / 空格切换。代码示例：EM 124.HSTECH；YFUS ^SOX；YJP 998457.T。').pack(anchor='w')
        self.label(frame,text='列表固定按：中国 → 美国 → 日本；各市场按规模及代表性预设近似排序（非实时市值）；波动率、汇率、国债、CPI后置。').pack(anchor='w')
        bar = ttk.Frame(frame)
        bar.pack(fill='x',pady=8)
        self.start_button=self.button(bar,text='开始采集',command=self.start)
        self.start_button.pack(side='left')
        self.stop_button=self.button(bar,text='停止并保存',command=self.stop,state='disabled')
        self.stop_button.pack(side='left',padx=8)
        self.progress = ttk.Progressbar(bar,mode='indeterminate',length=100)
        self.progress.pack(side='left',padx=8)
        ttk.Label(bar,textvariable=self.status).pack(side='left')
        self.button(bar,text='清空日志',command=lambda:self.log.delete('1.0','end')).pack(side='right')
        self.log=ScrolledText(frame,height=11,wrap='word',font=('Consolas',10))
        self.log.pack(fill='both',expand=True)
        self.write(self.t('启动时不勾选任何项目。全历史模式重新联网，保留已有缓存。自选 Excel 输出到 MarketHistory/Selections/本次运行目录。\n'))

    def t(self, text, **values):
        return translate(text, self.language_code, **values)

    def widget(self, factory, parent, text, **kwargs):
        result = factory(parent, text=self.t(text), **kwargs)
        self.localized.append((result, text))
        return result

    def label(self, parent, text, **kwargs):
        return self.widget(ttk.Label, parent, text, **kwargs)

    def button(self, parent, text, **kwargs):
        return self.widget(ttk.Button, parent, text, **kwargs)

    def label_frame(self, parent, text, **kwargs):
        return self.widget(ttk.LabelFrame, parent, text, **kwargs)

    def combo(self, parent, textvariable, values, **kwargs):
        widget = ttk.Combobox(parent, textvariable=textvariable, values=[self.t(x) for x in values], **kwargs)
        self.localized_combos.append((widget, textvariable, tuple(values)))
        return widget

    def canonical(self, variable):
        # Resolve the selected label without changing the stable Chinese ID.
        # 解析显示标签，不修改稳定的中文标识。
        for _, var, values in self.localized_combos:
            if var is variable:
                return next((v for v in values if self.t(v) == var.get()), values[0])
        return variable.get()

    def set_status(self, key, **values):
        self.status_key, self.status_values = key, values
        self.status.set(self.t(key, **values))

    def update_count(self):
        self.count.set(self.t('已勾选 {n} 项 / 可见 {v} 项', n=len(self.selected), v=len(self.visible)))

    def change_language(self, event=None):
        # Preserve filters, mode, checkboxes and running process across languages.
        # 切换语言时保留筛选、模式、勾选及当前采集进程。
        old = [(widget, var, values, self.canonical(var)) for widget, var, values in self.localized_combos]
        self.translating = True
        try:
            self.language_code = 'en' if self.language.get() == 'English' else 'zh'
            self.root.title(self.t('MarketHistory V1.0 | 金融数据采集'))
            for widget, label in self.localized:
                widget.configure(text=self.t(label))
            for widget, var, values, selected in old:
                widget.configure(values=[self.t(x) for x in values])
                var.set(self.t(selected))
            for col, label in self.headings.items():
                self.tree.heading(col, text=self.t(label))
            self.status.set(self.t(self.status_key, **self.status_values))
        finally:
            self.translating = False
        self.render()

    def write(self, text):
        self.log.insert('end',text)
        self.log.see('end')

    def render(self):
        if self.translating or not hasattr(self,'tree'): return
        self.tree.delete(*self.tree.get_children())
        self.visible = {}
        query = self.search.get().strip().casefold()
        for i,(key,(name,code,src,_)) in enumerate(ordered_items(self.items)):
            m,_ = key
            if self.canonical(self.market) not in ('全部市场',COUNTRIES[m]): continue
            group = category(m,code,name)
            if self.canonical(self.category) not in ('全部类别',group): continue
            if query not in f'{name} {code} {src} {key[1]} {group} {translate(name, "en")} {translate(src, "en")} {translate(group, "en")}'.casefold(): continue
            iid=str(i)
            self.visible[iid]=key
            self.tree.insert('', 'end', iid=iid, values=('☑' if key in self.selected else '☐',self.t(COUNTRIES[m]),self.t(group),self.t(name),code,self.t(src)))
        self.update_count()

    def toggle(self, keys):
        for key in keys:
            if key in self.selected: self.selected.remove(key)
            else: self.selected.add(key)
        for iid,key in self.visible.items():
            self.tree.set(iid,'checked','☑' if key in self.selected else '☐')
        self.update_count()

    def click(self,event):
        iid=self.tree.identify_row(event.y)
        if iid in self.visible and self.tree.identify_column(event.x)=='#1': self.toggle([self.visible[iid]])

    def double_click(self,event):
        iid=self.tree.identify_row(event.y)
        if iid in self.visible and self.tree.identify_column(event.x)!='#1': self.toggle([self.visible[iid]])

    def toggle_selected(self,event):
        self.toggle([self.visible[x] for x in self.tree.selection() if x in self.visible]); return 'break'

    def set_visible(self, checked):
        if checked: self.selected.update(self.visible.values())
        else: self.selected.difference_update(self.visible.values())
        self.render()

    def add_manual(self):
        try:
            provider=self.provider.get(); code=valid_code(provider,self.code.get()); name=self.name.get().strip() or code
            key=self.add_index(provider,code,name)
            self.selected.add(key)
            self.render()
            self.save_catalog()
        except ValueError as exc: messagebox.showerror(self.t('代码错误'), str(exc) if self.language_code == 'zh' else self.t('请输入符合所选来源的指数或板块代码。'))

    def save_catalog(self):
        try:
            temp=self.catalog_path.with_suffix('.tmp')
            temp.write_text(json.dumps([v[3] for v in self.items.values() if v[3]],ensure_ascii=False),encoding='utf-8')
            temp.replace(self.catalog_path)
        except OSError as exc: self.write(self.t('目录缓存保存失败：{error}\n', error=exc))

    def choose_dir(self):
        d=filedialog.askdirectory(initialdir=str(Path(self.out.get()).parent))
        if d: self.out.set(d)

    def open_dir(self):
        d=Path(self.out.get()).expanduser().resolve()
        if not d.exists(): messagebox.showinfo(self.t('目录'),self.t('尚未生成输出目录')); return
        if os.name=='nt': os.startfile(str(d))
        else: subprocess.Popen(['open' if sys.platform=='darwin' else 'xdg-open',str(d)])

    def build_command(self, stop_file):
        exe=Path(sys.executable)
        if exe.name.lower()=='pythonw.exe' and exe.with_name('python.exe').exists(): exe=exe.with_name('python.exe')
        command=[str(exe),'-u',str(ROOT/'market_history_core.py'),MODES[self.canonical(self.mode)], '--output',str(Path(self.out.get()).expanduser().resolve()),'--em-engine',self.engine.get(),'--stop-file',str(stop_file)]
        selection = {'select': [], 'custom_index': []}
        for key,_ in ordered_items(self.items):
            if key not in self.selected: continue
            market,name=key
            selection['select'].append(f'{market}/{name}')
            custom=self.items[key][3]
            if custom and not (custom[0]=='EM' and custom[1] in PRESETS) and (custom[0],custom[1]) not in OVERSEAS_PRESETS:
                selection['custom_index'].append(':'.join(custom))
        # Use a JSON manifest rather than a huge Windows command line.
        # 大量勾选时使用JSON清单，避免Windows命令行长度上限。
        self.selection_file=stop_file.with_suffix('.json')
        self.selection_file.write_text(json.dumps(selection,ensure_ascii=False),encoding='utf-8')
        command += ['--selection-file', str(self.selection_file)]
        return command

    def start(self):
        if self.process is not None or self.catalog_busy: return
        if not self.selected: messagebox.showwarning(self.t('请选择'),self.t('至少勾选一组数据')); return
        if len(self.selected)>100 and not messagebox.askyesno(self.t('大量采集'),self.t('已选择 {n} 项，可能耗时较长。确认开始？',n=len(self.selected))): return
        fd,name=tempfile.mkstemp(prefix='market_stop_'); os.close(fd); os.unlink(name)
        self.stop_file=Path(name)
        env=dict(os.environ,PYTHONIOENCODING='utf-8',PYTHONUNBUFFERED='1')
        try:
            command=self.build_command(self.stop_file)
            self.process=subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',errors='replace',env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except OSError as exc:
            if self.selection_file: self.selection_file.unlink(missing_ok=True)
            messagebox.showerror(self.t('启动失败'),str(exc)); self.stop_file=None; self.selection_file=None; return
        proc=self.process
        self.start_button.configure(state='disabled'); self.stop_button.configure(state='normal')
        self.progress.start(12); self.set_status('正在采集 {n} 项',n=len(self.selected))
        self.write(f'\n=== {self.mode.get()} | {len(self.selected)} 项 ===\n')
        def reader():
            try:
                for line in proc.stdout: self.events.put(('log',line))
            finally:
                proc.stdout.close(); self.events.put(('done',proc.wait()))
        threading.Thread(target=reader,daemon=True).start()

    def stop(self):
        if (self.process is not None or self.catalog_busy) and self.stop_file:
            self.stop_file.touch(); self.stop_button.configure(state='disabled')
            self.set_status('正在停止：等待当前请求返回并保存')
            self.write(self.t('\n已请求停止；正在执行的网络请求返回后安全停止。\n'))

    def poll(self):
        try:
            for _ in range(500):
                kind,value=self.events.get_nowait()
                if kind=='log': self.write(value)
                elif kind=='catalog':
                    for provider,code,name in value: self.add_index(provider,code,name)
                    self.write(self.t('目录返回 {n} 个指数；新增项目默认不勾选。\n',n=len(value)))
                    self.render()
                    self.save_catalog()
                elif kind=='catalog_done':
                    self.catalog_busy=False
                    if self.stop_file: self.stop_file.unlink(missing_ok=True)
                    self.stop_file=None
                    self.stop_button.configure(state='disabled')
                    self.start_button.configure(state='normal')
                    self.set_status('目录加载结束，请查看日志')
                    self.save_catalog()
                    if self.closing: self.root.destroy(); return
                elif kind=='done':
                    self.process=None
                    if self.stop_file: self.stop_file.unlink(missing_ok=True)
                    self.stop_file=None
                    if self.selection_file: self.selection_file.unlink(missing_ok=True)
                    self.selection_file=None
                    self.progress.stop(); self.start_button.configure(state='normal'); self.stop_button.configure(state='disabled')
                    self.set_status('完成' if value==0 else '已停止并保存' if value==130 else '完成但存在警告或错误，请查日志')
                    self.write(self.t('\n退出代码：{code}。请查看日志中的实际输出目录及 Sources。\n',code=value))
                    if self.closing: self.root.destroy(); return
        except queue.Empty: pass
        self.root.after(100,self.poll)

    def close(self):
        if self.process is not None or self.catalog_busy:
            if messagebox.askyesno(self.t('停止采集'),self.t('停止采集并保存后关闭窗口？')):
                self.closing=True; self.stop()
            return
        self.root.destroy()


def main():
    root=tk.Tk()
    MarketApp(root)
    root.mainloop()


if __name__=='__main__':
    main()
