"""결석신고서 데이터 파일(CSV / Excel) 파서"""
import csv
import os
from datetime import date

COLUMNS = ['번호', '이름', '학부모', '유형', '시작일', '종료일',
           '시작교시', '종료교시', '결석종류', '조퇴종류', '사유', '증빙서류']


def _parse_date(val):
    if val is None:
        return None
    s = str(val).strip()
    if s in ('', 'None', 'nan', 'NaT'):
        return None
    for sep in ('-', '/'):
        parts = s.split(sep)
        if len(parts) == 3:
            try:
                return date(int(parts[0]), int(parts[1]), int(parts[2]))
            except (ValueError, TypeError):
                continue
    return None


def _normalise(val):
    if val is None:
        return ''
    s = str(val).strip()
    return '' if s in ('None', 'nan', 'NaT') else s


def _build_students(header, rows):
    # 헤더 → 컬럼 인덱스 매핑
    col_idx = {}
    for i, h in enumerate(header):
        h2 = str(h).strip()
        if h2 in COLUMNS:
            col_idx[h2] = i

    students = []
    for row in rows:
        def get(col):
            idx = col_idx.get(col)
            return _normalise(row[idx] if idx is not None and idx < len(row) else '')

        s = {col: get(col) for col in COLUMNS}
        s['시작일'] = _parse_date(s['시작일'])
        s['종료일'] = _parse_date(s['종료일'])

        # 필수 필드 체크
        if s['이름'] and s['시작일'] and s['유형']:
            students.append(s)

    return students


def parse_file(filepath):
    """CSV 또는 Excel 파일을 파싱하여 학생 dict 리스트 반환"""
    ext = os.path.splitext(filepath)[1].lower()
    if ext in ('.xlsx', '.xls', '.xlsm'):
        return _parse_excel(filepath)
    elif ext == '.csv':
        return _parse_csv(filepath)
    else:
        raise ValueError(f'지원하지 않는 파일 형식: {ext}')


def _parse_excel(filepath):
    import openpyxl
    wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)

    header = [str(c).strip() if c is not None else '' for c in next(rows_iter)]
    rows = []
    for row in rows_iter:
        if any(c is not None and str(c).strip() not in ('', 'None', 'nan') for c in row):
            rows.append(list(row))
    wb.close()
    return _build_students(header, rows)


def _parse_csv(filepath):
    # UTF-8 BOM → CP949 순서로 인코딩 자동 감지
    for enc in ('utf-8-sig', 'utf-8', 'cp949', 'euc-kr'):
        try:
            with open(filepath, encoding=enc, newline='') as f:
                reader = csv.reader(f)
                header = next(reader)
                rows = [row for row in reader if any(c.strip() for c in row)]
            return _build_students(header, rows)
        except (UnicodeDecodeError, StopIteration):
            continue
    raise ValueError('CSV 파일 인코딩을 인식할 수 없습니다. UTF-8 또는 CP949로 저장해주세요.')


def make_sample_csv(out_path):
    """샘플 CSV 생성"""
    rows = [
        COLUMNS,
        ['6', '노가현', '노○○', '조퇴', '2026-03-11', '', '4', '7', '', '인정조퇴', '생리결', '담임교사확인서'],
        ['15', '홍길동', '홍서방', '결석', '2026-03-04', '2026-03-04', '', '', '질병', '', '감기 몸살', '담임교사확인서'],
    ]
    with open(out_path, 'w', encoding='utf-8-sig', newline='') as f:
        csv.writer(f).writerows(rows)
