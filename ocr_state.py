"""OCR 共享状态与常量。
所有子模块（ocr_capture / ocr_preprocess / ocr_templates / screen_ocr）
都从这里读取常量，避免重复定义和循环依赖。
"""

# 归一化尺寸 (W, H)
DIGIT_SIZE = (14, 20)
# 候选数字上限：只允许识别 0..5
DIGIT_CAP = 6
