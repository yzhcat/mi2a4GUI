# coding: utf-8
import re
from jsonrpyc import RPC
import fitz
import os



# 定义允许客户端调用的类
class MyTarget(object):
    def __init__(self):
        # 默认输出文件名
        self.output_file = "out.pdf"
        self.path_from_txt = False
        self.source_paths = []
        self.all_pdf_files = []
        # 创建一个缓冲区来捕获输出
        self.output_buffer = []

    def _log(self, message):
        """内部日志方法，将消息添加到缓冲区"""
        self.output_buffer.append(str(message))
        # 同时打印到控制台（如果直接运行）
        print(message)
    
    def get_logs(self):
        """获取所有日志并清空缓冲区"""
        logs = "\n".join(self.output_buffer)
        self.output_buffer = []
        return logs
    
    def clear_logs(self):
        """清空所有日志"""
        self.output_buffer = []
    
    # 读取发票金额
    def get_file_from_folders(self):
        """
        从指定的文件夹列表中获取所有PDF文件
        """

        self.all_pdf_files = []
        
        for source_folder in self.source_paths:
            if not os.path.exists(source_folder):
                self._log(f"警告：目录不存在: {source_folder}")
                continue
                
            self._log(f"扫描目录: {source_folder}")
            files_num = 0
            for file in os.listdir(source_folder):
                if file.lower().endswith('.pdf'):
                    self.all_pdf_files.append(os.path.join(source_folder, file))
                    files_num += 1
                    self._log(f"  找到文件: {file}")
            
            self._log(f"  目录 {source_folder} 共找到 {files_num} 个PDF文件")

    # 读取发票金额
    def read_invoice_amount(self,page):
        """
        从PDF文件中读取发票金额。
        核心思路：提取文本与坐标 -> 定位关键词 -> 匹配附近金额数字
        """
        amount = None

        # 提取带详细坐标信息的文本块
        # 使用 “dict” 或 “blocks” 格式以获得位置信息
        blocks = page.get_text("blocks")  # 每个block包含(x0, y0, x1, y1, "文本", ...)
        # 或使用：text_dict = page.get_text("dict")

        # 定义可能表示金额的关键词
        amount_keywords = ["价税合计", "合计", "金额", "¥", "￥", "小写"]

        # 可能存在多个金额，取最大的
        amount_max = 0.0

        # 遍历文本块，寻找关键词及附近的金额
        for block in blocks:
            x0, y0, x1, y1, text, block_no, block_type = block
            text_clean = text.strip()

            # 检查当前文本块是否包含关键词
            for keyword in amount_keywords:
                if keyword in text_clean:
                    # 策略A：关键词和金额在同一文本块内 (如“合计：¥128.50”)
                    # 使用正则表达式直接在当前文本块中查找金额数字
                    pattern = r'[¥￥]?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)'  # 匹配千分位和小数
                    match = re.search(pattern, text_clean)
                    if match:
                        amount = match.group(1).replace(',', '')  # 去除千分位逗号
                        
                        # 更新最大金额
                        if amount_max is None or float(amount) > float(amount_max):
                            amount_max = amount

        return amount_max

    # 读取发票金额
    def read_pdf_amount(self,pdf_file_path):
        """
        从PDF文件中读取发票金额。
        """
        single_pdf = fitz.open(pdf_file_path)
        # 获取第一页
        invoice_page = single_pdf[0]

        amount_max = self.read_invoice_amount(invoice_page)
        
        return amount_max
        
    def merge_invoices_fitz(self, all_pdf_files, output_path):
        """
        使用PyMuPDF将所有PDF文件，每4张合并到一个横向的A4页面上。
        """
        if not all_pdf_files:
            self._log("未找到任何PDF文件。")
            return False
        else:
            self._log(f"\n共 {len(all_pdf_files)} 个PDF文件，开始合并...")
        
        # 创建一个新的PDF文档
        new_pdf = fitz.open()
        amount_sum = 0.0
        
        # A4横向尺寸（以点为单位）
        a4_width = 842  # 横向宽度
        a4_height = 595  # 横向高度
        
        margin = 2 # 页边距
        usable_width = a4_width - 2 * margin # 可用宽度
        usable_height = a4_height - 2 * margin # 可用高度
        sub_width = usable_width / 2.0 # 子页面宽度
        sub_height = usable_height / 2.0 # 子页面高度
        
        # 处理每个PDF文件
        for index, pdf_file in enumerate(all_pdf_files):
            position_in_page = index % 4
            
            # 创建新页面
            if position_in_page == 0:
                page = new_pdf.new_page(width=a4_width, height=a4_height)
                # 画两条线四等分页面
                page.draw_line((margin, margin + sub_height), (margin + usable_width, margin + sub_height))
                page.draw_line((margin + sub_width, margin), (margin + sub_width, margin + usable_height))
            
            try:
                # 打开单个发票PDF
                single_pdf = fitz.open(pdf_file)
                
                # 获取第一页
                invoice_page = single_pdf[0]
                
                # 读取发票金额
                amount = self.read_invoice_amount(invoice_page)
                if amount:
                    amount_sum += float(amount)
                self._log(f"  发票 {os.path.basename(pdf_file)} 金额: {amount}")

                # 获取页面的矩形
                src_rect = invoice_page.rect
                
                # 计算目标位置
                col = position_in_page % 2
                row = position_in_page // 2
                
                x = margin + col * sub_width
                y = margin + row * sub_height
                
                # 计算缩放比例
                scale_width = sub_width / src_rect.width
                scale_height = sub_height / src_rect.height
                scale = min(scale_width, scale_height) * 0.95
                
                # 创建目标矩形
                dest_width = src_rect.width * scale
                dest_height = src_rect.height * scale
                
                # 居中
                x_offset = x + (sub_width - dest_width) / 2.0
                y_offset = y + (sub_height - dest_height) / 2.0
                
                dest_rect = fitz.Rect(x_offset, y_offset, 
                                    x_offset + dest_width, 
                                    y_offset + dest_height)
                
                # 将发票页面插入到新页面
                page.show_pdf_page(dest_rect, single_pdf, 0)
                
                single_pdf.close()
                
                self._log(f"  已处理: {os.path.basename(pdf_file)} -> 第{index//4+1}页，位置{position_in_page+1}")

            except Exception as e:
                self._log(f"  处理文件 {pdf_file} 时出错: {e}")
                return False
        
        # 保存合并的PDF
        new_pdf.save(output_path)
        new_pdf.close()
        
        self._log(f"\n处理完成！共合并了 {len(all_pdf_files)} 张发票。")
        self._log(f"输出文件已保存至: {output_path}")
        self._log(f"总金额: {amount_sum:.2f}")
        return True

    def log_help(self):
        self._log("使用方法: .\mi2a4.exe [路径1] [路径2] ... [输出文件名.pdf]")
        self._log("或者: .\mi2a4.exe [目录列表.txt]")
        self._log("默认输出文件名: out.pdf")
        self._log("-h: 查看帮助")

    def help_use_path_file(self):
        self._log("*.txt 格式:")
        self._log("\t每个目录占一行")
        self._log("\t第一行或最后一行如果是*.pdf，会作为输出文件名")
        self._log("示例:")
        self._log("./差旅补助")
        self._log("./出行住宿")
        self._log("out1.pdf")

    def parse_arguments(self, args):
        """
        解析命令行参数，返回源路径列表和输出文件名
        """
        # self._log(f"parse_arguments: {args}")
        if args[0] == "-h":
            self.log_help()
            self.help_use_path_file()
            return

        # 检查第一个参数是否是.txt文件
        if args and args[0].lower().endswith('.txt'):
            self.path_from_txt = True

        # 文件路径列表
        file_paths = []
        # 从txt文件读取路径
        if self.path_from_txt:
            try:
                with open(args[0], 'r', encoding='utf-8') as f:
                    file_paths = [line.strip() for line in f.readlines() if line.strip()]
            except Exception as e:
                self._log(f"读取文件 {args[0]} 时出错: {e}")
                return
        else:
            file_paths = args

        # 检查第一个和最后一个参数是否是.pdf文件
        if file_paths and file_paths[0].lower().endswith('.pdf'):
            self.output_file = file_paths[0]
            file_paths = file_paths[1:]  # 移除输出文件名
        elif file_paths and file_paths[-1].lower().endswith('.pdf'):
            self.output_file = file_paths[-1]
            file_paths = file_paths[:-1]  # 移除输出文件名

        # 收集所有源路径
        self.source_paths = []
        for file_path in file_paths:
            if os.path.isdir(file_path):
                self.source_paths.append(file_path)

        # 获取所有PDF文件
        self.get_file_from_folders()
        if not self.all_pdf_files:
            self._log("未找到任何PDF文件。")
            return
        
        # 合并PDF文件
        # 合并PDF文件
        success = self.merge_invoices_fitz(self.all_pdf_files, self.output_file)
        
        if success:
            self._log(f"处理完成，共合并了 {file_count} 张发票")
        else:
            self._log("合并过程出错")
        
        
    def test_print(self, args):
        self._log(f"test_print: {args}")
        return "test_print_re:" + args


if __name__ == "__main__":
    RPC( MyTarget() ) #启动 JSON-RPC 服务端