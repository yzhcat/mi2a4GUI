import os
import re

from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF

from c2n import chinese_to_number
import aardio
original_print = print
def custom_print(*args, **kwargs):
    # 输出到控制台
    output = " ".join(map(str, args))
    original_print(*args, **kwargs)
    aardio.log_(output)

print = custom_print

# 获取布局列表信息
def get_layouts_info():
    """获取所有布局的信息"""
    layouts_info = {}
    for layout, info in LAYOUTS.items():
        layouts_info[info.get_description()] = layout
    return layouts_info

@dataclass
class PDFLayoutsInfo:
    """PDF布局信息类，用于存储不同布局的配置参数"""

    page_width: float
    page_height: float
    cols: int
    rows: int

    @property
    def items_per_page(self) -> int:
        return self.cols * self.rows

    @property
    def orientation(self) -> str:
        return "横向" if self.page_width > self.page_height else "竖向"

    def get_description(self) -> str:
        """获取布局描述"""
        return f"{self.orientation} {self.cols}x{self.rows}"


# 定义A4页面尺寸
PAGE_SIZE = (595, 842)

# 定义所有布局
LAYOUTS = {
    "2x2_h": PDFLayoutsInfo(PAGE_SIZE[1], PAGE_SIZE[0], 2, 2),
    "1x2_v": PDFLayoutsInfo(PAGE_SIZE[0], PAGE_SIZE[1], 1, 2),
    "1x3_v": PDFLayoutsInfo(PAGE_SIZE[0], PAGE_SIZE[1], 1, 3),
    "2x4_v": PDFLayoutsInfo(PAGE_SIZE[0], PAGE_SIZE[1], 2, 4),
}
DEFAULT_LAYOUT = "2x2_h"
DEFAULT_ALIGN = "center"  # 默认对齐方式：center, left, right


# 读取发票金额
def read_pdf_amount(pdf_file: str) -> float:
    """
    从PDF文件中读取发票金额。
    """
    with fitz.open(pdf_file) as single_pdf:
        # 获取第一页
        invoice_page = single_pdf[0]
        amount_max = read_invoice_amount(invoice_page)
        print(f"[INFO]:  发票 {pdf_file} 金额: {amount_max}")
        return amount_max


# 读取发票金额方法选择
def read_invoice_amount(page: fitz.Page, method: str = "auto") -> float:
    """
    读取页面发票金额，根据method选择不同的方法。
    auto: 自动选择方法(优先使用大写金额方法，若失败则使用最大数值方法)
    max: 使用最大数值方法
    cap: 使用大写金额方法
    """
    if method == "cap":
        # 使用大写金额方法
        return func_cap_amount(page)
    elif method == "max":
        # 使用最大数值方法
        return func_num_amount(page)
    else:  # auto
        # 优先使用大写金额方法
        amount = func_cap_amount(page)
        if amount > 0:
            return amount
        # 如果大写金额方法失败，使用最大数值方法
        return func_num_amount(page)


# 方案一：通过大写金额确定总额
def func_cap_amount(page: fitz.Page) -> float:
    """
    从PDF页面中读取发票大写金额。
    """
    pdfText = str(page.get_text())

    # 遍历文本块，寻找关键词及附近的金额大写数字
    print("-" * 20)
    print("[INFO]:  正在提取大写金额...")
    # 发票金额大写格式通常是规范的，且只有1个大写格式的金额， 使用宽松的正则表达式匹配
    pattern = r"[零壹贰叁肆伍陆柒捌玖拾佰仟万亿圆元角分整]{2,}"
    amount_match = re.search(pattern, pdfText)

    if not amount_match:
        print("[INFO]:  发票无大写金额")
        return 0.0
    monStr = amount_match.group()
    print(f"[INFO]:  捕获大写金额[{monStr}]")
    amount = chinese_to_number(monStr)
    return float(amount)


# 方案二：通过最大数值确定总额
def func_num_amount(page: fitz.Page) -> float:
    """
    从PDF页面中读取发票金额。
    核心思路：提取文本与坐标 -> 定位关键词 -> 匹配附近金额数字
    """
    amount = 0.0

    # 提取带详细坐标信息的文本块
    # 使用 “dict” 或 “blocks” 格式以获得位置信息
    blocks = page.get_text("blocks")  # 每个block包含(x0, y0, x1, y1, "文本", ...)
    # 或使用：text_dict = page.get_text("dict")

    # 定义可能表示金额的关键词
    amount_keywords = ["价税合计", "合计", "金额", "¥", "￥", "小写"]

    # 可能存在多个金额，取最大的
    amount_max = 0.0

    # 遍历文本块，寻找关键词及附近的金额
    print("-" * 20)
    print("[INFO]:  正在分析文本块以提取金额...")
    for block in blocks:
        _, _, _, _, text, _, _ = block
        text_clean = text.replace(" ", "").strip()  # 去除空格

        # 检查当前文本块是否包含关键词
        for keyword in amount_keywords:
            if keyword in text_clean:
                # 策略A：关键词和金额在同一文本块内 (如"合计：¥155670.562")
                # 使用正则表达式直接在当前文本块中查找金额数字
                # 支持任意位数小数，支持间隔点作为小数点
                pattern = r"[¥￥]?\s*(\d+(?:,\d{3})*(?:[.·]\d+)?)"  # 匹配任意长度数字，支持千分位和任意位数小数，支持间隔点
                match = re.search(pattern, text_clean)
                if match:
                    amount = (
                        match.group(1).replace(",", "").replace("·", ".")
                    )  # 去除千分位逗号，将间隔点替换为小数点

                    # 更新最大金额
                    if float(amount) > amount_max:
                        print(
                            f"[INFO]:  查找金额，关键词: '{keyword}'，文本: '{text_clean}'，匹配结果: {match.group(1)}"
                        )
                        amount_max = float(amount)
    return amount_max


def check_file_exists(output_path: str) -> str:
    """
    检查输出文件是否存在。
    如果存在，会在文件名后添加数字后缀，直到找到一个不存在的文件名。
    """
    path = Path(output_path)
    if not path.exists():
        return output_path

    base_name = path.stem
    ext = path.suffix
    counter = 1

    while True:
        new_path = path.with_name(f"{base_name}_{counter}{ext}")
        try:
            # 尝试创建文件
            new_path.touch(exist_ok=False)
            new_path.unlink()  # 删除测试文件
            return str(new_path)
        except FileExistsError:
            counter += 1


def merge_invoices_fitz(
    all_pdf_files,
    output_path: str,
    layout=DEFAULT_LAYOUT,
    align=DEFAULT_ALIGN,
    sum_amount=True,
) -> str:
    """
    使用PyMuPDF将所有PDF文件按照指定布局合并到页面上。

    参数:
    - all_pdf_files: PDF文件路径列表
    - output_path: 输出文件路径
    - layout: 布局类型，默认值为DEFAULT_LAYOUT
    - align: 对齐方式，默认值为DEFAULT_ALIGN
    - sum_amount: 是否计算总金额，默认值为True
    """

    if not all_pdf_files:
        print("[WARNING]:未找到任何PDF文件。")
        return ""
    else:
        print(f"[INFO]: 共 {len(all_pdf_files)} 个PDF文件，开始合并...")
        print(f"[INFO]: 布局: {layout}, 对齐方式: {align}")

    # 创建一个新的PDF文档
    new_pdf = fitz.open()

    amount_sum = 0.0
    page = None

    # 获取布局配置
    if layout not in LAYOUTS:
        print(f"[WARNING]:未知布局 '{layout}'，使用默认布局 {DEFAULT_LAYOUT}")
        layout = DEFAULT_LAYOUT

    layout_info = LAYOUTS[layout]
    page_width = layout_info.page_width
    page_height = layout_info.page_height
    cols = layout_info.cols
    rows = layout_info.rows
    items_per_page = layout_info.items_per_page
    orientation = layout_info.orientation

    margin = 2  # 页边距
    usable_width = page_width - 2 * margin  # 可用宽度
    usable_height = page_height - 2 * margin  # 可用高度
    sub_width = usable_width / cols  # 子页面宽度
    sub_height = usable_height / rows  # 子页面高度

    # 处理每个PDF文件
    for index, pdf_file in enumerate(all_pdf_files):
        position_in_page = index % items_per_page

        # 创建新页面
        if position_in_page == 0:
            page = new_pdf.new_page(width=page_width, height=page_height)

            # 画分割线
            # 绘制水平分割线
            for i in range(1, rows):
                y = margin + i * sub_height
                page.draw_line((margin, y), (margin + usable_width, y))

            # 绘制垂直分割线
            for i in range(1, cols):
                x = margin + i * sub_width
                page.draw_line((x, margin), (x, margin + usable_height))

        try:
            # 打开单个发票PDF
            single_pdf = fitz.open(pdf_file)

            # 获取第一页
            invoice_page = single_pdf[0]

            # 读取发票金额
            if sum_amount:
                amount = read_invoice_amount(invoice_page)
                amount_sum += float(amount)
                print(f"[INFO]:  发票 {os.path.basename(pdf_file)} 金额: {amount}")

            # 获取页面的矩形
            src_rect = invoice_page.rect

            # 计算目标位置
            col = position_in_page % cols
            row = position_in_page // cols

            x = margin + col * sub_width
            y = margin + row * sub_height

            # 计算缩放比例
            scale_width = sub_width / src_rect.width
            scale_height = sub_height / src_rect.height
            scale = min(scale_width, scale_height) * 0.95  # 稍微缩小一点以留出边距

            # 创建目标矩形
            dest_width = src_rect.width * scale
            dest_height = src_rect.height * scale

            # 根据对齐方式计算x_offset
            if align == "left":
                x_offset = x
            elif align == "right":
                x_offset = x + (sub_width - dest_width)
            else:  # center
                x_offset = x + (sub_width - dest_width) / 2.0

            # 垂直方向始终居中
            y_offset = y + (sub_height - dest_height) / 2.0

            dest_rect = fitz.Rect(
                x_offset, y_offset, x_offset + dest_width, y_offset + dest_height
            )

            # 将发票页面插入到新页面
            if page is None:
                raise RuntimeError("页面未初始化")
            page.show_pdf_page(dest_rect, single_pdf, 0)

            single_pdf.close()

            print(
                f"[INFO]:  已处理: {os.path.basename(pdf_file)} -> 第{index // items_per_page + 1}页，位置{position_in_page + 1}"
            )

        except Exception as e:
            print(f"[ERROR]:  处理文件 {pdf_file} 时出错: {e}")

    # 保存合并的PDF
    output_path = check_file_exists(output_path)
    new_pdf.save(output_path)
    new_pdf.close()

    print(f"\n处理完成！共合并了 {len(all_pdf_files)} 张发票。")
    print(f"[INFO]: 输出文件已保存至: {output_path}")
    print(f"[INFO]: 布局: {orientation} {cols}x{rows}")
    print(f"[INFO]: 对齐方式: {align}")
    if sum_amount:
        print(f"[INFO]: 总金额: {amount_sum:.2f}")
    return output_path