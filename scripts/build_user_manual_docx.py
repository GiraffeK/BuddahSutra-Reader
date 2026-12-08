"""
產生《大正新脩大藏經・AI 翻譯與古大德註疏》Microsoft Word 使用說明書（.docx）。
純 Python 標準函式庫實作（無需額外安裝 python-docx），支援繁體中文微軟正黑體排版、
重點技巧色塊框、表格與實機操作截圖嵌入。

輸出路徑：docs/大正新脩大藏經AI閱讀系統_使用說明書.docx
"""

import os
import struct
import zipfile
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(ROOT, "docs", "大正新脩大藏經AI閱讀系統_使用說明書.docx")

IMG_NVIDIA_PROBE = r"C:\Users\Hsueh\.gemini\antigravity\brain\5aa522fe-c8ad-4bbc-817d-e3aa6907ff03\.user_uploaded\media_1796697221464_bc66aa82.jpg"
IMG_GEMINI_PICKER = r"C:\Users\Hsueh\.gemini\antigravity\brain\5aa522fe-c8ad-4bbc-817d-e3aa6907ff03\.user_uploaded\media_1796697250789_8b286a9e.jpg"

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"


def get_jpeg_size(path: str) -> tuple[int, int]:
    """讀取 JPEG 寬高（像素）。"""
    with open(path, "rb") as f:
        data = f.read()
    i = 2
    while i < len(data):
        while i < len(data) and data[i] == 0xFF:
            i += 1
        if i >= len(data):
            break
        marker = data[i]
        i += 1
        if marker in (0xC0, 0xC1, 0xC2, 0xC3):
            h, w = struct.unpack(">HH", data[i + 3 : i + 7])
            return w, h
        if i + 2 > len(data):
            break
        seg_len = struct.unpack(">H", data[i : i + 2])[0]
        i += seg_len
    return 600, 1200


class DocxBuilder:
    def __init__(self) -> None:
        self.body_parts: list[str] = []
        self.images: list[tuple[str, str, str]] = []
        self._img_seq = 0

    def _rpr(self, size_pt: float = 11, bold: bool = False, color: str = "2D241B", font: str = "Microsoft JhengHei") -> str:
        sz = int(round(size_pt * 2))
        b_tag = "<w:b/><w:bCs/>" if bold else ""
        return (
            f'<w:rPr>'
            f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>'
            f'{b_tag}'
            f'<w:color w:val="{color}"/>'
            f'<w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/>'
            f'</w:rPr>'
        )

    def _run(self, text: str, size_pt: float = 11, bold: bool = False, color: str = "2D241B", font: str = "Microsoft JhengHei") -> str:
        return f'<w:r>{self._rpr(size_pt, bold, color, font)}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'

    def add_banner(self, title: str, subtitle: str, meta: str) -> None:
        self.body_parts.append(
            f'<w:tbl>'
            f'<w:tblPr><w:tblW w:w="9360" w:type="dxa"/>'
            f'<w:tblBorders>'
            f'<w:top w:val="single" w:sz="18" w:space="0" w:color="8C5A2B"/>'
            f'<w:bottom w:val="single" w:sz="12" w:space="0" w:color="C9A76A"/>'
            f'<w:left w:val="none"/><w:right w:val="none"/>'
            f'</w:tblBorders>'
            f'<w:tblCellMar><w:top w:w="200" w:type="dxa"/><w:bottom w:w="180" w:type="dxa"/>'
            f'<w:left w:w="220" w:type="dxa"/><w:right w:w="220" w:type="dxa"/></w:tblCellMar>'
            f'</w:tblPr>'
            f'<w:tr><w:tc><w:tcPr><w:tcW w:w="9360" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="FAF3E3"/></w:tcPr>'
            f'<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="40" w:after="80"/></w:pPr>'
            f'{self._run(title, 20, True, "6B411C")}</w:p>'
            f'<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="0" w:after="80"/></w:pPr>'
            f'{self._run(subtitle, 12, True, "8C5A2B")}</w:p>'
            f'<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="0" w:after="20"/></w:pPr>'
            f'{self._run(meta, 9.5, False, "6B5B47")}</w:p>'
            f'</w:tc></w:tr></w:tbl>'
        )

    def add_h1(self, text: str) -> None:
        self.body_parts.append(
            f'<w:p><w:pPr>'
            f'<w:pBdr><w:bottom w:val="single" w:sz="8" w:space="4" w:color="D5BE92"/></w:pBdr>'
            f'<w:spacing w:before="240" w:after="90"/><w:keepNext/>'
            f'</w:pPr>{self._run(text, 14.5, True, "6B411C")}</w:p>'
        )

    def add_h2(self, text: str) -> None:
        self.body_parts.append(
            f'<w:p><w:pPr><w:spacing w:before="150" w:after="55"/><w:keepNext/></w:pPr>'
            f'{self._run(text, 11.8, True, "8C5A2B")}</w:p>'
        )

    def add_para(self, segments: list[tuple[str, bool, str]] | str, space_after: int = 75, indent_left: int = 0) -> None:
        if isinstance(segments, str):
            runs = self._run(segments, 10.5, False, "2D241B")
        else:
            runs = "".join(self._run(t, 10.5, b, c) for t, b, c in segments)
        ind = f'<w:ind w:left="{indent_left}"/>' if indent_left else ""
        self.body_parts.append(
            f'<w:p><w:pPr><w:spacing w:before="15" w:after="{space_after}" w:line="310" w:lineRule="auto"/>{ind}</w:pPr>{runs}</w:p>'
        )

    def add_bullet(self, lead: str, body: str) -> None:
        runs = self._run("• ", 10.5, True, "8C5A2B") + self._run(lead, 10.5, True, "3A2816") + self._run(body, 10.5, False, "2D241B")
        self.body_parts.append(
            f'<w:p><w:pPr><w:spacing w:before="15" w:after="60" w:line="305" w:lineRule="auto"/>'
            f'<w:ind w:left="340" w:hanging="180"/></w:pPr>{runs}</w:p>'
        )

    def add_callout(self, title: str, lines: list[str], fill: str = "FAF3E3", border: str = "B58642", title_color: str = "6B411C") -> None:
        ps = [
            f'<w:p><w:pPr><w:spacing w:before="20" w:after="55"/></w:pPr>{self._run(title, 11, True, title_color)}</w:p>'
        ]
        for ln in lines:
            ps.append(
                f'<w:p><w:pPr><w:spacing w:before="12" w:after="42" w:line="295" w:lineRule="auto"/></w:pPr>'
                f'{self._run(ln, 10, False, "36291B")}</w:p>'
            )
        self.body_parts.append(
            f'<w:tbl>'
            f'<w:tblPr><w:tblW w:w="9360" w:type="dxa"/><w:tblInd w:w="0" w:type="dxa"/>'
            f'<w:tblBorders>'
            f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{border}"/>'
            f'<w:top w:val="single" w:sz="4" w:space="0" w:color="E5D8BF"/>'
            f'<w:right w:val="single" w:sz="4" w:space="0" w:color="E5D8BF"/>'
            f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="E5D8BF"/>'
            f'</w:tblBorders>'
            f'<w:tblCellMar><w:top w:w="110" w:type="dxa"/><w:bottom w:w="95" w:type="dxa"/>'
            f'<w:left w:w="180" w:type="dxa"/><w:right w:w="160" w:type="dxa"/></w:tblCellMar>'
            f'</w:tblPr>'
            f'<w:tr><w:tc><w:tcPr><w:tcW w:w="9360" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="{fill}"/></w:tcPr>'
            f'{"".join(ps)}</w:tc></w:tr></w:tbl>'
            f'<w:p><w:pPr><w:spacing w:before="0" w:after="55"/></w:pPr></w:p>'
        )

    def add_table(self, headers: list[str], rows: list[list[str]], col_widths: list[int]) -> None:
        tr_list = []
        h_cells = []
        for text, w in zip(headers, col_widths):
            h_cells.append(
                f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="EFE3C8"/></w:tcPr>'
                f'<w:p><w:pPr><w:spacing w:before="38" w:after="38"/></w:pPr>{self._run(text, 10, True, "5A3615")}</w:p></w:tc>'
            )
        tr_list.append(f'<w:tr><w:trPr><w:tblHeader/></w:trPr>{"".join(h_cells)}</w:tr>')

        for idx, row in enumerate(rows):
            bg = "FFFFFF" if idx % 2 == 0 else "FCF9F2"
            cells = []
            for c_i, (text, w) in enumerate(zip(row, col_widths)):
                cells.append(
                    f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="{bg}"/></w:tcPr>'
                    f'<w:p><w:pPr><w:spacing w:before="38" w:after="38" w:line="275" w:lineRule="auto"/></w:pPr>'
                    f'{self._run(text, 9.8, c_i == 0, "2D241B")}</w:p></w:tc>'
                )
            tr_list.append(f'<w:tr>{"".join(cells)}</w:tr>')

        self.body_parts.append(
            f'<w:tbl>'
            f'<w:tblPr><w:tblW w:w="{sum(col_widths)}" w:type="dxa"/>'
            f'<w:tblBorders>'
            f'<w:top w:val="single" w:sz="6" w:space="0" w:color="D5BE92"/>'
            f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="D5BE92"/>'
            f'<w:left w:val="single" w:sz="4" w:space="0" w:color="E5D8BF"/>'
            f'<w:right w:val="single" w:sz="4" w:space="0" w:color="E5D8BF"/>'
            f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E5D8BF"/>'
            f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="E5D8BF"/>'
            f'</w:tblBorders>'
            f'<w:tblCellMar><w:top w:w="65" w:type="dxa"/><w:bottom w:w="65" w:type="dxa"/>'
            f'<w:left w:w="105" w:type="dxa"/><w:right w:w="105" w:type="dxa"/></w:tblCellMar>'
            f'</w:tblPr>{"".join(tr_list)}</w:tbl>'
            f'<w:p><w:pPr><w:spacing w:before="0" w:after="65"/></w:pPr></w:p>'
        )

    def _register_image(self, src_path: str) -> tuple[str, int, int]:
        self._img_seq += 1
        rid = f"rIdImg{self._img_seq}"
        ext = os.path.splitext(src_path)[1].lower().lstrip(".") or "jpg"
        if ext == "jpeg":
            ext = "jpg"
        arc = f"word/media/image{self._img_seq}.{ext}"
        self.images.append((rid, arc, src_path))
        w, h = get_jpeg_size(src_path)
        return rid, w, h

    def _drawing_xml(self, rid: str, cx: int, cy: int, doc_pr_id: int, name: str) -> str:
        return (
            f'<w:r><w:drawing>'
            f'<wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/>'
            f'<wp:docPr id="{doc_pr_id}" name="{escape(name)}"/>'
            f'<wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="{A_NS}" noChangeAspect="1"/></wp:cNvGraphicFramePr>'
            f'<a:graphic xmlns:a="{A_NS}"><a:graphicData uri="{PIC_NS}">'
            f'<pic:pic xmlns:pic="{PIC_NS}">'
            f'<pic:nvPicPr><pic:cNvPr id="{doc_pr_id}" name="{escape(name)}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            f'</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
        )

    def add_side_by_side_images(self, img1: tuple[str, str], img2: tuple[str, str], width_inches: float = 2.6) -> None:
        cells = []
        for src, caption in (img1, img2):
            if not os.path.isfile(src):
                continue
            rid, w, h = self._register_image(src)
            cx = int(width_inches * 914400)
            cy = int(cx * (h / max(1, w)))
            drawing = self._drawing_xml(rid, cx, cy, 100 + self._img_seq, os.path.basename(src))
            cells.append(
                f'<w:tc><w:tcPr><w:tcW w:w="4680" w:type="dxa"/></w:tcPr>'
                f'<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="40" w:after="50"/></w:pPr>{drawing}</w:p>'
                f'<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="0" w:after="40"/></w:pPr>{self._run(caption, 9.2, False, "6B5B47")}</w:p>'
                f'</w:tc>'
            )
        if cells:
            self.body_parts.append(
                f'<w:tbl><w:tblPr><w:tblW w:w="9360" w:type="dxa"/>'
                f'<w:tblBorders><w:top w:val="none"/><w:bottom w:val="none"/><w:left w:val="none"/><w:right w:val="none"/><w:insideH w:val="none"/><w:insideV w:val="none"/></w:tblBorders>'
                f'</w:tblPr><w:tr>{"".join(cells)}</w:tr></w:tbl>'
                f'<w:p><w:pPr><w:spacing w:before="0" w:after="55"/></w:pPr></w:p>'
            )

    def save(self, out_path: str) -> None:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        document_xml = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}" xmlns:wp="{WP_NS}" xmlns:a="{A_NS}" xmlns:pic="{PIC_NS}">'
            f'<w:body>{"".join(self.body_parts)}'
            f'<w:sectPr>'
            f'<w:pgSz w:w="11906" w:h="16838"/>'
            f'<w:pgMar w:top="1080" w:right="1260" w:bottom="1080" w:left="1260" w:header="560" w:footer="560" w:gutter="0"/>'
            f'</w:sectPr></w:body></w:document>'
        )

        rels_items = [
            '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        ]
        for rid, arc, _ in self.images:
            target = arc.replace("word/", "", 1)
            rels_items.append(
                f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="{target}"/>'
            )
        doc_rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(rels_items)
            + "</Relationships>"
        )

        root_rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>'
        )

        content_types_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="jpg" ContentType="image/jpeg"/>'
            '<Default Extension="png" ContentType="image/png"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
            '</Types>'
        )

        styles_xml = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:styles xmlns:w="{W_NS}">'
            f'<w:docDefaults><w:rPrDefault><w:rPr>'
            f'<w:rFonts w:ascii="Microsoft JhengHei" w:hAnsi="Microsoft JhengHei" w:eastAsia="Microsoft JhengHei" w:cs="Microsoft JhengHei"/>'
            f'<w:sz w:val="21"/><w:szCs w:val="21"/>'
            f'</w:rPr></w:rPrDefault></w:docDefaults></w:styles>'
        )

        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types_xml)
            zf.writestr("_rels/.rels", root_rels_xml)
            zf.writestr("word/document.xml", document_xml)
            zf.writestr("word/_rels/document.xml.rels", doc_rels_xml)
            zf.writestr("word/styles.xml", styles_xml)
            for _, arc, src in self.images:
                zf.write(src, arc)


def build_manual() -> None:
    doc = DocxBuilder()

    doc.add_banner(
        "🪷 大正新脩大藏經・AI 翻譯與古大德註疏",
        "使用說明書與實戰技巧（Ver1.20）",
        "線上免安裝網址：https://giraffek.github.io/BuddahSutra-Reader/   ｜   系統內「⚙️ 設定 → ❓ 幫助」隨時可查",
    )

    # ===== 一、30 秒快速上手 =====
    doc.add_h1("一、30 秒快速上手（新手必看）")
    doc.add_para(
        "本系統收錄《大正新脩大藏經》2,457 部經典目錄與歷代古大德註疏，免註冊、免安裝，打開網址即可讀經、查註疏、看台灣直排注音與聽經朗讀；填入個人免費 API Key 後即可啟用 AI 白話翻譯。"
    )

    doc.add_callout(
        "⭐ 最重要技巧：固定「加入主畫面／放桌面」當成 App 使用！",
        [
            "本系統的 AI 譯文、API 金鑰、自訂正音與下載的佛經，都安全保存在您本機瀏覽器的「專屬儲存空間」裡（絕不上傳第三方伺服器）。",
            "⚠️ 請特別注意：在 LINE 裡直接點開、用 Edge 開、用 Safari/Chrome 開、跟放在桌面捷徑開啟，各自使用「不同」的儲存空間！",
            "✅ 最佳做法：第一次用手機 Safari（iPhone）或 Chrome（Android）打開網址後，直接「加入主畫面」固定放在手機桌面。以後每次都點桌面圖示開啟，操作就像原生 App，翻譯好的經文永遠留著、不用重譯！",
        ],
        fill="FFF6E5",
        border="C47A2C",
        title_color="7A3E0A",
    )

    doc.add_bullet("iPhone 放桌面：", "用 Safari 開啟網址 → 點下方「分享（□↑）」→ 選「加入主畫面」→ 點「新增」。")
    doc.add_bullet("Android 放桌面：", "用 Chrome 開啟網址 → 點右上角「⋮」→ 選「加到主畫面」→ 點「新增」。")
    doc.add_bullet("電腦版：", "固定使用同一個瀏覽器（如 Edge 或 Chrome）並加入書籤，避免用「無痕模式」（關閉視窗會清空本機資料）。")

    # ===== 二、主畫面功能一覽 =====
    doc.add_h1("二、主畫面功能一覽")
    doc.add_table(
        ["區塊／按鈕", "功能說明與實用技巧"],
        [
            ["📚 目錄（左上 ☰）", "瀏覽 2,457 部大正藏經典。標「已入庫」者已存本機秒開；標「雲端」者點一下即自動從 CBETA 下載入庫，不看也可點垃圾桶退回雲端釋放空間。"],
            ["📖 經文與金色底線", "凡是底下帶有「金色底線」的經句，代表已經翻譯完成並存檔！點一下即可 0 秒查看白話翻譯，完全不耗 AI 額度。"],
            ["✨ AI 翻譯", "點擊未翻譯的經句即可即時翻譯（含白話直譯、口語新譯、法義解析、名相註解）。往下捲動閱讀時，上方「被翻譯原文」會自動凍結置頂，方便逐句對照。"],
            ["📜 古大德註疏", "點任一句經文，自動順向對齊歷代祖師註疏段落；可隨時切換不同祖師，並點「✨ AI 白話導讀」將文言註疏翻成白話。"],
            ["🔍 搜尋功能", "目錄內搜尋框＝專搜「經名／部別」；頂部 🔍＝專搜「本卷內文關鍵字」並可用 ▲／▼ 逐筆跳轉。"],
        ],
        [2300, 7060],
    )

    # ===== 三、免費 API Key 申請步驟詳解 =====
    doc.add_h1("三、免費 AI API Key 申請教學（Google Gemini 與 NVIDIA NIM）")
    doc.add_para(
        "本系統採「個人金鑰（BYOK）」設計，強烈建議把 Google Gemini 與 NVIDIA NIM 兩組免費金鑰都申請好並填進系統——兩邊各自獨立儲存，若其中一邊尖峰塞車或當日額度用完，只要切換引擎即可無縫繼續譯經！（兩組申請網址皆可在程式內「⚙️ 設定 → ℹ️ 關於」一鍵複製或直接開啟。）"
    )

    doc.add_h2("A. Google Gemini API Key 申請步驟（約 2 分鐘，完全免費）")
    doc.add_bullet("步驟 1：", "開啟 Google AI Studio 金鑰頁面：https://aistudio.google.com/app/apikey（需先登入您的 Google／Gmail 帳號）。")
    doc.add_bullet("步驟 2：", "點選頁面上的「Create API key（建立 API 金鑰）」，依畫面提示選擇建立於新專案（或現有專案）。")
    doc.add_bullet("步驟 3：", "畫面會產生一串以「AIzaSy」開頭的英數代碼，點右側「複製」按鈕。")
    doc.add_bullet("步驟 4：", "回到本系統，點右上角「⚙️ 設定」→「🤖 引擎」→ 選「✨ Gemini API」→ 貼入金鑰並按「儲存 Gemini 金鑰」（可按「測試連線」確認綠燈）。")
    doc.add_callout(
        "💡 Gemini 免費層額度小常識",
        [
            "• 免費層不需綁定信用卡即可使用，但設有「每分鐘請求上限（RPM）」與「每日請求上限（RPD）」。",
            "• 每日配額於美國太平洋時間午夜 00:00（台灣時間每天下午 16:00）自動重置歸零。",
            "• 不同型號（如 3.5-flash-lite、3.6-flash、3.1-flash-lite）各自享有獨立額度，系統在單一型號額度滿時會自動切換備援型號，您也可手動改選其他 🟢 綠燈型號。",
        ],
        fill="F4F8FC",
        border="3B74A8",
        title_color="255B8A",
    )

    doc.add_h2("B. NVIDIA NIM API Key 申請步驟（約 3 分鐘，免費大額度）")
    doc.add_bullet("步驟 1：", "開啟 NVIDIA Build 金鑰頁面：https://build.nvidia.com/settings/api-keys。")
    doc.add_bullet("步驟 2：", "點右上角登入或註冊免費 NVIDIA 帳號（可直接用 Google 帳號登入，首次註冊需完成信箱驗證）。")
    doc.add_bullet("步驟 3：", "進入 API Keys 頁面後，點選「Generate API Key（產生金鑰）」，輸入任意名稱（例如 SutraReader）並建立。")
    doc.add_bullet("步驟 4：", "立刻複製以「nvapi-」開頭的完整金鑰（⚠️ 此金鑰只在產生當下完整顯示一次，請先貼入本系統保存）。")
    doc.add_bullet("步驟 5：", "回到本系統「⚙️ 設定」→「🤖 引擎」→ 選「🟢 NVIDIA NIM」→ 貼入「nvapi-...」金鑰。")
    doc.add_bullet("步驟 6（重要）：", "下方的「Cloudflare Worker 代理網址」系統已預填好預設網址，一般使用者完全不用修改、保持預設即可直接按「儲存 NVIDIA 金鑰」！")
    doc.add_bullet("步驟 7：", "想改用 NVIDIA 譯經時，把「目前啟用 AI 引擎」下拉改選為「NVIDIA NIM」即可（內建 Nemotron 550B、Kimi K3.1 Pro、Step 5、GLM 5.3 等中文古籍強項模型）。")

    # ===== 四、選模型技巧與連續譯經 =====
    doc.add_h1("四、選模型看「🟢 綠燈」技巧與「🔄 連續譯經」")

    doc.add_h2("1. 挑選模型必學技巧：打開「背景檢測」挑綠燈！")
    doc.add_para(
        "免費 AI 伺服器偶爾會遇尖峰擁擠（顯示 🔴 失敗 503）或額度滿（顯示 🟡 配額已滿 429）。打開「⚙️ 設定 → 🤖 引擎」時，系統會自動在背景逐一檢測各模型連線狀態，您也可以隨時點「🔄 重新檢測全部」："
    )
    doc.add_bullet("技巧 1（只挑 🟢 綠燈）：", "點開模型下拉選單，直接挑選標示「🟢 可連線（含毫秒延遲）」的模型並儲存，立刻恢復流暢翻譯！")
    doc.add_bullet("技巧 2（雙引擎切換）：", "若 Gemini 當日額度全滿，切到「NVIDIA NIM」就能立刻接著翻譯，完全不必等到隔天。")

    doc.add_side_by_side_images(
        (IMG_NVIDIA_PROBE, "圖 1：點「🔄 重新檢測全部」即時查看目前可用模型數"),
        (IMG_GEMINI_PICKER, "圖 2：遇 🔴 503／🟡 429 時，改選 🟢 綠燈模型即可秒恢復"),
    )

    doc.add_h2("2. 「🔄 連續譯經」：自動從目前這句一路翻到本卷結束")
    doc.add_bullet("按鈕位置：", "手機版點任一句經文後，底部 3 鈕快捷列中間即是「🔄 連續譯經」；電腦版位於右側 AI 面板標題列「收合」按鈕左側。")
    doc.add_bullet("兩種模式自選：", "啟動時可選「⏭️ 略過已翻譯（只翻未譯句，最省時省額度）」或「🔁 遇到已譯也重譯」。")
    doc.add_bullet("內建 4 層防卡機制：", "單句 60 秒硬性逾時自動重試／略過、遇 429 每分鐘限速自動冷卻倒數（15s→30s→45s）續跑、1.2 秒友善節流，進度橫幅即時顯示等待秒數並附「⏭️ 略過／⏹ 停止」鈕。翻譯完成之句會即時亮起金色底線。")

    # ===== 五、聽經朗讀、注音、正音與手機鎖屏顯示 =====
    doc.add_h1("五、聽經朗讀、台灣直排注音與「📱 手機鎖屏顯示」詳解")

    doc.add_h2("1. 朗讀原文、直排注音與正音詞典")
    doc.add_bullet("🔊 朗讀原文：", "點「朗讀原文」即從目前選取句開讀（未選句時自動跳過序文、從正經開讀）；朗讀中點擊任意經句可立刻跳轉續讀，並可調整語速（0.8x～1.5x）與男／女聲。")
    doc.add_bullet("字右側直排注音：", "點工具列「注音:關」可三段循環切換「關 → 難字（僅標生僻字與破音字）→ 全字」。朗讀發音與注音嚴格同步（《楞嚴經》全 10 卷已依佛陀教育基金會注音版逐字校訂 2,100+ 處讀音）。")
    doc.add_bullet("📖 正音詞典：", "若聽到某字詞想改讀音，點朗讀列旁「📖 正音」，輸入「原詞 → 改唸為」（例：還至本處 → 環至本處），可先「🔊 試聽讀音」再新增；僅修正發音、絕不更動經文原字。")

    doc.add_h2("2. ☁️ 手機鎖屏不斷音（MP3 語音服務）與 📱 6 種鎖屏顯示模式")
    doc.add_para(
        "一般手機瀏覽器內建語音在按下電源鍵鎖屏後容易被系統暫停；若於「📖 正音」彈窗最下方填入「☁️ 手機鎖屏不斷音 MP3 語音服務（Hugging Face Space）」網址，語音選單會出現「曉臻／雲哲（鎖屏MP3）」，鎖屏後依然能像聽 Podcast 一樣不斷音朗讀，且 100% 套用全部佛經正音詞典！"
    )
    doc.add_para(
        "鎖屏朗讀時，手機鎖屏畫面的媒體卡片會同步顯示經文。您可至「⚙️ 設定 → 📱 鎖屏」依閱讀習慣挑選以下 6 種顯示模式（變更後立即生效）："
    )

    doc.add_table(
        ["鎖屏顯示模式", "畫面呈現效果與推薦使用情境"],
        [
            ["6行封面（滿6行・倒數2字預切）", "【預設推薦】鎖屏封面以大字顯示 6 行經文，唸到該頁最後 2 字時提前預切下一頁，眼睛跟讀最順暢，特別適合大字閱讀。"],
            ["6行封面（第5行完翻頁・第6行接首行）", "唸完第 5 行即翻頁，並將原本第 6 行保留在下一頁第 1 行，避免跨頁時忘記上一句尾端，上下文銜接最自然。"],
            ["10行封面（滿10行・倒數2字預切・精簡字）", "在相同鎖屏封面框內改以精簡字級容納 10 行（每行最寬 18 字並具備中文標點避頭尾規則），單頁經文量最多、翻頁次數最少。"],
            ["6行封面（逐行高亮跟讀）", "像卡拉 OK 字幕一樣，唸到哪一行就即時高亮標示該行，一眼就能找到目前聽到的位置。"],
            ["雙行即時經文（零閃爍・最即時）", "不重繪封面圖，改由系統鎖屏標題／副標題欄即時呈現兩行經文，切換零閃爍、反應最快。"],
            ["極簡省電（僅經名與卷／句進度）", "只顯示目前經名與卷／句進度，不繪製經文封面，適合純閉眼聽經、追求最省電與最省流量的情境。"],
        ],
        [3300, 6060],
    )

    # ===== 六、譯文保護與匯出備份技巧 =====
    doc.add_h1("六、譯文保護與匯出備份技巧（必讀！）")
    doc.add_callout(
        "💾 譯經很耗時，養成定期「匯出備份」的好習慣！",
        [
            "翻譯完一卷或整部經典非常珍貴，為避免換手機、誤清瀏覽器快取導致譯文遺失，建議每譯完一兩卷就備份一次：",
            "1. 點右上角「⚙️ 設定」→ 切換到「📦 知識庫」分頁。",
            "2. 點「📥 匯出個人知識庫備份 (JSON)」，把檔案存到手機檔案、電腦或雲端硬碟。",
            "3. 日後換新手機、換瀏覽器，或想把整部譯好的經典分享給法友，只要在同樣位置點「📤 匯入知識庫備份 (JSON)」，系統會自動合併還原，不會覆蓋掉其他既有譯文！",
        ],
        fill="EFF7F1",
        border="2C6E49",
        title_color="1F5235",
    )

    # ===== 七、設定 5 大分頁總覽與 Q&A =====
    doc.add_h1("七、系統設定 5 大分頁總覽與常見問題（Q&A）")
    doc.add_table(
        ["設定分頁", "功能總覽"],
        [
            ["🤖 引擎", "切換 Gemini API / NVIDIA NIM / 本機 Ollama、貼入 API Key、選擇模型、一鍵背景檢測模型紅綠燈狀態。"],
            ["📦 知識庫", "匯出／匯入個人譯文備份 (JSON)、檢視已入庫經卷與本機占用空間、清除雲端入庫佛經或 IndexedDB。"],
            ["📱 鎖屏", "選擇手機鎖屏朗讀時的 6 種封面／文字顯示模式（6 行、10 行、逐行高亮、雙行零閃爍、極簡省電）。"],
            ["❓ 幫助", "內建完整使用說明書與實戰技巧（含 API Key 申請步驟、鎖屏說明、備份方式與 Q&A），隨時點開即查。"],
            ["ℹ️ 關於", "檢視目前運作模式、一鍵複製線上分享網址，以及一鍵複製／開啟 Gemini 與 NVIDIA API Key 申請網址。"],
        ],
        [1850, 7510],
    )

    doc.add_h2("常見問題速查")
    doc.add_bullet("Q1：為什麼昨天譯好的句子，今天從 LINE 點開卻不見了？", "A：因為 LINE 內建瀏覽器與 Safari/Chrome/桌面捷徑各自使用獨立的本機儲存空間。請固定從加入桌面的圖示開啟，資料就會一直在；也可透過「📦 知識庫 → 匯出／匯入 JSON」搬移資料。")
    doc.add_bullet("Q2：翻譯時出現 503 或 429 錯誤怎麼辦？", "A：打開「⚙️ 設定 → 🤖 引擎 → 🔄 重新檢測全部」，直接挑選一個亮「🟢 可連線」的模型儲存，或把引擎切換為另一組（Gemini ↔ NVIDIA NIM）即可。")
    doc.add_bullet("Q3：NVIDIA NIM 的 Cloudflare Worker 代理網址需要自己填嗎？", "A：不需要！系統已預設填好可用代理網址，直接貼上您的 nvapi- 金鑰並按「儲存 NVIDIA 金鑰」即可使用。")
    doc.add_bullet("Q4：我的 API Key 與翻譯資料安全嗎？", "A：100% 僅存於您本機瀏覽器（LocalStorage / IndexedDB），絕不上傳至任何第三方伺服器。")
    doc.add_bullet("Q5：怎麼確認自己是否已更新到最新版本？", "A：點開「⚙️ 設定」，標題列右側膠囊標籤會顯示版本號（如 Ver1.20）；若仍是舊版，下拉重新整理網頁即可。")

    doc.save(OUT_PATH)
    print(f"[OK] Saved Word manual: {OUT_PATH} ({os.path.getsize(OUT_PATH) / 1024:.1f} KB)")


if __name__ == "__main__":
    build_manual()
