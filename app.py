"""결석신고서 자동 생성기 - Tkinter UI"""
import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from datetime import date as _date
from src.parser import parse_file, make_sample_csv
from src.builder import build_hwpx


def _parse_date_str(s):
    """'YYYY-MM-DD' 또는 'YYYY/MM/DD' 문자열 → date 객체 (실패 시 None)"""
    s = s.strip()
    if not s:
        return None
    for sep in ('-', '/'):
        parts = s.split(sep)
        if len(parts) == 3:
            try:
                return _date(int(parts[0]), int(parts[1]), int(parts[2]))
            except (ValueError, TypeError):
                continue
    return None

# 미리보기 테이블에 보여줄 컬럼
PREVIEW_COLS = ['번호', '이름', '유형', '시작일', '종료일', '사유', '증빙서류']
COL_WIDTHS   = [55, 90, 65, 90, 90, 140, 110]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('결석신고서 자동 생성기')
        self.resizable(True, True)
        self.minsize(720, 520)
        self.geometry('820x580')

        self._students   = []
        self._edit_entry = None          # 현재 열려있는 인라인 편집 Entry
        self._sort_col   = None          # 현재 정렬 기준 컬럼
        self._sort_asc   = True          # True=오름차순, False=내림차순
        self._filepath  = tk.StringVar()
        self._grade     = tk.StringVar(value='2')
        self._class_num = tk.StringVar(value='2')
        self._outpath   = tk.StringVar(
            value=os.path.join(os.path.expanduser('~'), 'Desktop', '결석신고서_출력.hwpx'))
        self._status    = tk.StringVar(value='파일을 선택해주세요.')
        self._count_var = tk.StringVar(value='0명')

        self._build_ui()

    # ── UI 구성 ──────────────────────────────────────────────────────────────

    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use('clam')
        except Exception:
            pass

        # 전체 패딩
        main = ttk.Frame(self, padding=10)
        main.pack(fill='both', expand=True)

        # ── [1] 학교 설정 + 파일 선택 ────────────────────────────────────────
        row0 = ttk.Frame(main)
        row0.pack(fill='x', pady=(0, 6))

        ttk.Label(row0, text='학년:').pack(side='left')
        ttk.Combobox(row0, textvariable=self._grade,
                     values=['1', '2', '3'], width=3,
                     state='readonly').pack(side='left', padx=(2, 14))

        ttk.Label(row0, text='반:').pack(side='left')
        ttk.Entry(row0, textvariable=self._class_num, width=4).pack(side='left', padx=(2, 20))

        ttk.Separator(row0, orient='vertical').pack(side='left', fill='y', padx=10)

        ttk.Label(row0, text='데이터 파일:').pack(side='left')
        ttk.Entry(row0, textvariable=self._filepath, width=34,
                  state='readonly').pack(side='left', padx=(4, 4))
        ttk.Button(row0, text='파일 선택…',
                   command=self._select_file).pack(side='left', padx=2)
        ttk.Button(row0, text='샘플 CSV',
                   command=self._save_sample).pack(side='left', padx=2)

        # ── [2] 미리보기 ─────────────────────────────────────────────────────
        preview_frame = ttk.LabelFrame(main, text='데이터 미리보기', padding=4)
        preview_frame.pack(fill='both', expand=True, pady=(0, 6))

        count_row = ttk.Frame(preview_frame)
        count_row.pack(fill='x')
        ttk.Label(count_row, textvariable=self._count_var,
                  foreground='#1a6bbf').pack(side='right')

        tree_wrap = ttk.Frame(preview_frame)
        tree_wrap.pack(fill='both', expand=True)

        self._tree = ttk.Treeview(tree_wrap, columns=PREVIEW_COLS,
                                  show='headings', height=9,
                                  selectmode='browse')
        for col, w in zip(PREVIEW_COLS, COL_WIDTHS):
            self._tree.heading(col, text=col,
                               command=lambda c=col: self._sort_by(c))
            self._tree.column(col, width=w, anchor='center', minwidth=40)

        vsb = ttk.Scrollbar(tree_wrap, orient='vertical',
                            command=self._tree.yview)
        hsb = ttk.Scrollbar(tree_wrap, orient='horizontal',
                            command=self._tree.xview)
        self._tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self._tree.bind('<Double-1>', self._start_edit)

        self._tree.grid(row=0, column=0, sticky='nsew')
        vsb.grid(row=0, column=1, sticky='ns')
        hsb.grid(row=1, column=0, sticky='ew')
        tree_wrap.rowconfigure(0, weight=1)
        tree_wrap.columnconfigure(0, weight=1)

        # ── [3] 저장 위치 ─────────────────────────────────────────────────────
        row2 = ttk.Frame(main)
        row2.pack(fill='x', pady=(0, 6))

        ttk.Label(row2, text='저장 위치:').pack(side='left')
        ttk.Entry(row2, textvariable=self._outpath, width=52).pack(
            side='left', padx=(4, 4), expand=True, fill='x')
        ttk.Button(row2, text='변경…',
                   command=self._select_outpath).pack(side='left', padx=2)

        # ── [4] 생성 버튼 + 진행 상태 ────────────────────────────────────────
        bottom = ttk.Frame(main)
        bottom.pack(fill='x')

        self._gen_btn = ttk.Button(
            bottom, text='  ▶  생성하기  ', command=self._generate, width=18)
        self._gen_btn.pack(side='left', padx=(0, 10))

        progress_frame = ttk.Frame(bottom)
        progress_frame.pack(side='left', fill='x', expand=True)

        self._progress = ttk.Progressbar(
            progress_frame, mode='determinate', length=300)
        self._progress.pack(fill='x')
        ttk.Label(progress_frame, textvariable=self._status,
                  foreground='gray').pack(anchor='w')

    # ── 정렬 ──────────────────────────────────────────────────────────────────

    def _sort_by(self, col):
        """컬럼 헤더 클릭 시 _students 정렬 후 트리 갱신"""
        if self._sort_col == col:
            self._sort_asc = not self._sort_asc
        else:
            self._sort_col = col
            self._sort_asc = True

        def _key(s):
            val = s.get(col, '') or ''
            if col == '번호':
                try:
                    return int(val)
                except (ValueError, TypeError):
                    return 0
            return str(val)

        self._students.sort(key=_key, reverse=not self._sort_asc)
        self._refresh_tree()

        # 헤더에 방향 표시
        arrow = ' ▲' if self._sort_asc else ' ▼'
        for c in PREVIEW_COLS:
            label = c + (arrow if c == col else '')
            self._tree.heading(c, text=label)

    def _refresh_tree(self):
        """_students 내용으로 트리뷰 전체 재렌더링"""
        self._tree.delete(*self._tree.get_children())
        for s in self._students:
            row = [str(s.get(col, '') or '') for col in PREVIEW_COLS]
            self._tree.insert('', 'end', values=row)

    # ── 인라인 셀 편집 ────────────────────────────────────────────────────────

    def _start_edit(self, event):
        """미리보기 셀 더블클릭 → 인라인 Entry로 편집"""
        if self._tree.identify_region(event.x, event.y) != 'cell':
            return

        iid = self._tree.identify_row(event.y)
        col = self._tree.identify_column(event.x)   # '#1', '#2', …
        if not iid or not col:
            return

        col_idx  = int(col[1:]) - 1
        col_name = PREVIEW_COLS[col_idx]
        bbox     = self._tree.bbox(iid, col)
        if not bbox:
            return
        x, y, width, height = bbox

        current = self._tree.item(iid, 'values')[col_idx]

        # 기존 편집창이 열려있으면 닫기
        if self._edit_entry:
            self._edit_entry.destroy()
            self._edit_entry = None

        var   = tk.StringVar(value=current)
        entry = ttk.Entry(self._tree, textvariable=var)
        entry.place(x=x, y=y, width=width, height=height)
        entry.focus_set()
        entry.select_range(0, 'end')
        self._edit_entry = entry

        def _save(event=None):
            if not self._edit_entry:
                return
            new_val = var.get().strip()
            # Treeview 업데이트
            vals         = list(self._tree.item(iid, 'values'))
            vals[col_idx] = new_val
            self._tree.item(iid, values=vals)
            # _students 딕셔너리 업데이트
            row_idx = self._tree.index(iid)
            if row_idx < len(self._students):
                student = self._students[row_idx]
                if col_name in ('시작일', '종료일'):
                    student[col_name] = _parse_date_str(new_val)
                else:
                    student[col_name] = new_val
            entry.destroy()
            self._edit_entry = None

        def _cancel(event=None):
            if self._edit_entry:
                entry.destroy()
                self._edit_entry = None

        entry.bind('<Return>',   _save)
        entry.bind('<Tab>',      _save)
        entry.bind('<Escape>',   _cancel)
        entry.bind('<FocusOut>', _save)

    # ── 이벤트 핸들러 ─────────────────────────────────────────────────────────

    def _select_file(self):
        path = filedialog.askopenfilename(
            title='데이터 파일 선택',
            filetypes=[('Excel / CSV', '*.xlsx *.xls *.xlsm *.csv'),
                       ('All files', '*.*')]
        )
        if not path:
            return
        self._filepath.set(path)
        self._load_preview(path)

    def _load_preview(self, path):
        try:
            students = parse_file(path)
            self._students = students
            self._tree.delete(*self._tree.get_children())
            for s in students:
                row = []
                for col in PREVIEW_COLS:
                    val = s.get(col, '')
                    row.append(str(val) if val else '')
                self._tree.insert('', 'end', values=row)
            self._count_var.set(f'{len(students)}명 로드됨')
            self._status.set(f'{len(students)}명 데이터 로드 완료.')
        except Exception as e:
            messagebox.showerror('파일 오류', str(e))
            self._status.set('파일 로드 실패.')

    def _select_outpath(self):
        path = filedialog.asksaveasfilename(
            title='저장 위치 선택',
            defaultextension='.hwpx',
            filetypes=[('HWPX 파일', '*.hwpx'), ('All files', '*.*')]
        )
        if path:
            self._outpath.set(path)

    def _save_sample(self):
        path = filedialog.asksaveasfilename(
            title='샘플 CSV 저장',
            initialfile='결석신고서_샘플.csv',
            defaultextension='.csv',
            filetypes=[('CSV', '*.csv')]
        )
        if path:
            try:
                make_sample_csv(path)
                messagebox.showinfo('완료', f'샘플 CSV가 저장되었습니다:\n{path}')
            except Exception as e:
                messagebox.showerror('오류', str(e))

    def _generate(self):
        if not self._students:
            messagebox.showwarning('경고', '먼저 데이터 파일을 선택해주세요.')
            return
        outpath = self._outpath.get().strip()
        if not outpath:
            messagebox.showwarning('경고', '저장 위치를 지정해주세요.')
            return
        grade     = self._grade.get().strip()
        class_num = self._class_num.get().strip()
        if not class_num.isdigit():
            messagebox.showwarning('경고', '반 번호를 올바르게 입력해주세요.')
            return

        self._gen_btn.config(state='disabled')
        self._progress['value'] = 0
        self._status.set('생성 중…')

        def _run():
            try:
                def on_progress(i, total):
                    pct = int(i / total * 100) if total > 0 else 0
                    self.after(0, lambda p=pct, ci=i, t=total:
                               (self._progress.config(value=p),
                                self._status.set(f'처리 중… {ci}/{t}명')))

                build_hwpx(self._students, grade, class_num, outpath, on_progress)
                self.after(0, self._on_done, outpath)
            except Exception as e:
                self.after(0, lambda err=str(e):
                           (messagebox.showerror('생성 실패', err),
                            self._status.set('오류 발생.'),
                            self._gen_btn.config(state='normal')))

        threading.Thread(target=_run, daemon=True).start()

    def _on_done(self, outpath):
        self._progress['value'] = 100
        self._status.set(f'완료: {os.path.basename(outpath)}')
        self._gen_btn.config(state='normal')
        if messagebox.askyesno(
                '생성 완료',
                f'결석신고서 {len(self._students)}명분 생성 완료!\n\n'
                f'{outpath}\n\n파일을 지금 열어볼까요?'):
            os.startfile(outpath)


# ── 진입점 ──────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    app = App()
    app.mainloop()
