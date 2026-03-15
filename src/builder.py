"""결석신고서 HWPX 빌더
template.hwpx를 기반으로 여러 학생의 결석신고서를 1파일 다페이지로 생성
"""
import copy
import io
import os
import sys
import zipfile
from datetime import timedelta

from lxml import etree

HP = 'http://www.hancom.co.kr/hwpml/2011/paragraph'

# ── XML 유틸 ─────────────────────────────────────────────────────────────────

def _tag(name):
    return '{%s}%s' % (HP, name)


def _find_t(el, substr):
    """el 하위에서 substr을 포함하는 첫 번째 <hp:t> 노드 반환"""
    for node in el.iter(_tag('t')):
        if node.text and substr in node.text:
            return node
    return None


def _find_all_t(el, substr):
    return [n for n in el.iter(_tag('t')) if n.text and substr in n.text]


def _check_replace(text, kw):
    """□ keyword → ▣ keyword"""
    return text.replace('□ ' + kw, '▣ ' + kw)


def _set_or_add_text(cell_el, text):
    """셀 내 첫 번째 <hp:run>에 텍스트 설정 (빈 run이어도 동작)"""
    run = cell_el.find('.//' + _tag('run'))
    if run is None:
        return
    t_el = run.find(_tag('t'))
    if t_el is None:
        t_el = etree.SubElement(run, _tag('t'))
    t_el.text = text


# ── 학생 1명분 XML 수정 ───────────────────────────────────────────────────────

def _modify_para(para, student, grade, class_num):
    tbl = para.find('.//' + _tag('tbl'))
    trs = [r for r in tbl if r.tag == _tag('tr')]
    유형 = student['유형']
    시작 = student['시작일']
    종료 = student.get('종료일')
    보고일 = 시작 + timedelta(days=7)

    # ── tr[2]: 학반 / 성명 ───────────────────────────────
    cells = list(trs[2])
    n = _find_t(cells[1], '학년')
    if n is not None:
        n.text = '%s학년  %s반  %s번' % (grade, class_num, student['번호'])
    _set_or_add_text(cells[3], student['이름'])

    # ── tr[3]: 결석 기간 ─────────────────────────────────
    cells = list(trs[3])
    n = _find_t(cells[2], '2026년')
    if n is not None:
        if 유형 == '결석':
            end = 종료 if 종료 else 시작   # 종료일 없으면 시작일 = 1일 결석
            days = (end - 시작).days + 1
            n.text = '2026년  %d월  %d일 ~   %d월   %d일 ( %d )일간' % (
                시작.month, 시작.day, end.month, end.day, days)
        else:
            n.text = ''

    # ── tr[4]: 지각/조퇴 기간 ────────────────────────────
    cells = list(trs[4])
    n = _find_t(cells[1], '2026년')
    if n is not None:
        if 유형 != '결석':
            s교시 = student.get('시작교시', '')
            e교시 = student.get('종료교시', '')
            n.text = '2026년  %2d월  %2d일        %s교시 ~      %s교시' % (
                시작.month, 시작.day, s교시, e교시)
        else:
            n.text = ''

    # ── tr[5]: 결석 종류 체크박스 ────────────────────────
    cells = list(trs[5])
    n = _find_t(cells[2], '인정결석')
    if n is not None:
        text = '□ 인정결석 □ 질병결석 □ 기타결석'
        if 유형 == '결석':
            kw_map = {'인정': '인정결석', '질병': '질병결석', '기타': '기타결석'}
            kw = kw_map.get(student.get('결석종류', '').strip(), '')
            if kw:
                text = _check_replace(text, kw)
        n.text = text

    # ── tr[6]: 지각/조퇴 종류 체크박스 ──────────────────
    cells = list(trs[6])
    jt = student.get('조퇴종류', '').strip()
    if 유형 != '결석' and jt:
        kws1 = ['인정지각', '인정조퇴', '인정결과']
        kws2 = ['기타지각', '기타조퇴', '기타결과']
        for n in _find_all_t(cells[1], '인정지각'):
            if jt in kws1:
                n.text = _check_replace(n.text, jt)
        for n in _find_all_t(cells[1], '기타지각'):
            if jt in kws2:
                n.text = _check_replace(n.text, jt)

    # ── tr[7]: 사유 ──────────────────────────────────────
    cells = list(trs[7])
    _set_or_add_text(cells[1], student.get('사유', ''))

    # ── tr[8]: 증빙서류 체크박스 ─────────────────────────
    cells = list(trs[8])
    jeungbi = student.get('증빙서류', '').strip()
    check_map = {
        # 첫 번째 체크박스: '□ 진단서, 소견서, 진료 확인서, 처방전 등'
        '진단서':        '진단서',
        '소견서':        '진단서',
        '진료확인서':    '진단서',
        '진료 확인서':   '진단서',
        '처방전':        '진단서',
        '병원영수증':    '진단서',
        # 나머지 체크박스
        '담임교사확인서': '담임교사 확인서',
        '관련공문':       '관련 공문',
        '기타':          '기타:',
    }
    for n in cells[1].iter(_tag('t')):
        if n.text:
            for csv_v, xml_kw in check_map.items():
                if jeungbi == csv_v and ('□ ' + xml_kw) in n.text:
                    n.text = _check_replace(n.text, xml_kw)

    # ── tr[9]: 신고일 / 학생 서명 / 학부모 서명 ──────────
    cells = list(trs[9])
    n = _find_t(cells[0], '2026년')
    if n is not None:
        n.text = '2026년  %d월  %d일' % (보고일.month, 보고일.day)
    n = _find_t(cells[0], '학  생:')
    if n is not None:
        n.text = '학  생:  %s   (서명)' % student['이름']
    n = _find_t(cells[0], '학부모:')
    if n is not None:
        학부모 = student.get('학부모', '').strip()
        if 학부모:
            n.text = '학부모:  %s   (서명)' % 학부모

    # ── tr[10]: 담임교사 확인일 ──────────────────────────
    cells = list(trs[10])
    n = _find_t(cells[0], '2026년')
    if n is not None:
        n.text = '2026년  %d월  %d일' % (보고일.month, 보고일.day)


# ── 리소스 경로 ───────────────────────────────────────────────────────────────

def _resource(*parts):
    if hasattr(sys, '_MEIPASS'):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


# ── 메인 빌더 ─────────────────────────────────────────────────────────────────

def build_hwpx(students, grade, class_num, output_path, progress_cb=None):
    """여러 학생 → 1인 1페이지 HWPX 파일 생성

    Args:
        students:    학생 dict 리스트 (parser.parse_file 반환값)
        grade:       학년 (str)
        class_num:   반 (str)
        output_path: 저장 경로 (.hwpx)
        progress_cb: (current, total) 콜백 (선택)
    """
    tmpl_path = _resource('assets', 'template.hwpx')

    # ── 템플릿 ZIP 읽기
    with zipfile.ZipFile(tmpl_path, 'r') as z:
        files = {name: z.read(name) for name in z.namelist()}

    # ── header.xml: secPr 단락(paraPr id=23)의 줄간격을 최소화
    #    (첫 페이지에서 secPr 단락이 빈 줄로 보이는 문제 해결)
    HH = 'http://www.hancom.co.kr/hwpml/2011/head'
    hroot = etree.fromstring(files['Contents/header.xml'])
    for para_pr in hroot.iter('{%s}paraPr' % HH):
        if para_pr.get('id') == '23':
            for ls in para_pr.iter('{%s}lineSpacing' % HH):
                ls.set('type', 'FIXED')
                ls.set('value', '100')
    files['Contents/header.xml'] = etree.tostring(
        hroot, xml_declaration=True, encoding='UTF-8', standalone=True)

    # ── section0.xml 파싱
    root = etree.fromstring(files['Contents/section0.xml'])

    # root의 직계 자식: [0]=secPr단락, [1]=표 단락
    children = list(root)
    tbl_para = children[1]
    root.remove(tbl_para)

    # secPr 단락의 linesegarray를 최소화하여 첫 페이지 빈 줄 제거
    sec_para = children[0]
    for lineseg in sec_para.iter(_tag('lineseg')):
        lineseg.set('vertsize', '1')
        lineseg.set('textheight', '1')
        lineseg.set('baseline', '1')
        lineseg.set('spacing', '0')

    # ── 학생별 단락 클론 및 수정
    total = len(students)
    for i, student in enumerate(students):
        if progress_cb:
            progress_cb(i, total)
        clone = copy.deepcopy(tbl_para)
        if i > 0:
            clone.set('pageBreak', '1')
        try:
            _modify_para(clone, student, grade, class_num)
        except Exception as e:
            raise RuntimeError(
                f'[{i+1}번째 학생 "{student.get("이름", "?")}"] 처리 오류: {e}'
            ) from e
        root.append(clone)

    if progress_cb:
        progress_cb(total, total)

    # ── section0.xml 직렬화
    new_xml = etree.tostring(
        root, xml_declaration=True, encoding='UTF-8', standalone=True
    )
    files['Contents/section0.xml'] = new_xml

    # ── HWPX(ZIP) 출력
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zout:
        for name, data in files.items():
            if name == 'mimetype':
                zout.writestr(zipfile.ZipInfo(name), data,
                              compress_type=zipfile.ZIP_STORED)
            else:
                zout.writestr(name, data)
    buf.seek(0)
    with open(output_path, 'wb') as f:
        f.write(buf.read())
