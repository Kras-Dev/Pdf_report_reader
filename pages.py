import os
import io  
import re
import fitz  
import pytesseract
from PIL import Image, ImageEnhance, ImageFilter
import logging

# Настройка режима: 'DEBUG', 'INFO' или 'WARNING'
LOG_MODE = 'WARNING'  

# Автоматически преобразуем строку в системную константу logging
numeric_level = getattr(logging, LOG_MODE.upper(), None)

logging.basicConfig(
    level=numeric_level,
    format='%(asctime)s - [%(levelname)s] - %(message)s',
    force=True
)

logger = logging.getLogger(__name__)

# Путь к Tesseract
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TESSERACT_PATH = os.path.join(BASE_DIR, 'external_tools', 'Tesseract-OCR', 'tesseract.exe')
pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH

if not os.path.exists(TESSERACT_PATH):
    raise FileNotFoundError(f"Tesseract не найден по пути: {TESSERACT_PATH}")

def auto_rotate_image(image: Image.Image) -> tuple[Image.Image, int]:
    """Определяет ориентацию текста с помощью Tesseract OSD и поворачивает изображение."""
    try:
        osd = pytesseract.image_to_osd(image, config='--psm 0')
        rotation_angle = 0
        for line in osd.split('\n'):
            if 'Rotate:' in line:
                rotation_angle = int(line.split(':')[1].strip())
                break
        if rotation_angle != 0:
            image = image.rotate(-rotation_angle, expand=True)
            return image, rotation_angle
    except Exception:
        return image, 0
    return image, 0


def preprocess_image(image: Image.Image) -> Image.Image:
    """Улучшает качество изображения без потери деталей."""
    image = image.convert('L')
    enhancer = ImageEnhance.Contrast(image)
    image = enhancer.enhance(2.0)
    image = image.filter(ImageFilter.UnsharpMask(radius=2, percent=150))
    return image


def extract_text_from_page(page: fitz.Page, doc: fitz.Document, page_number: int) -> str:
    """Извлекает текст со страницы с автоматическим переключением на OCR."""
    # 1. Проверяем наличие быстрого текстового слоя
    fitz_text = page.get_text() or ""
    clean_fitz = fitz_text.strip()
    image_list = page.get_images(full=True)
    
    if len(clean_fitz) > 50:
        return fitz_text
    elif len(clean_fitz) > 0 and not image_list:
        return fitz_text

    # 2. Если текста нет — обрабатываем как скан
    if image_list:
        try:
            xref = image_list[0][0]
            base_image = doc.extract_image(xref)
            image_bytes = base_image["image"]
            page_image = Image.open(io.BytesIO(image_bytes))
        except Exception:
            # Фолбэк на рендеринг, если встроенная картинка повреждена или не парсится
            pix = page.get_pixmap(dpi=300)
            page_image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    else:
        # Рендерим страницу в Pixmap с высоким DPI (если текста нет и картинок в структуре нет)
        pix = page.get_pixmap(dpi=300)
        page_image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples) 
    
    # Поворот и предобработка
    page_image, rotation_angle = auto_rotate_image(page_image)
    if rotation_angle:
        logger.info(f"Страница {page_number}: обнаружен разворот на {rotation_angle}°")

    page_image = preprocess_image(page_image)
    
    # # OCR с разными PSM режимами
    raw_text = pytesseract.image_to_string(page_image, lang='rus', config='--psm 3')
    # if len(raw_text.strip()) < 100:
    #     raw_text = pytesseract.image_to_string(page_image, lang='rus', config='--psm 6')
    letters_only = re.sub(r'[^a-zA-Zа-яА-ЯёЁ]', '', raw_text)
    
    if len(letters_only) < 40:
        logger.info(f"Страница {page_number}: низкое качество PSM 3 ({len(letters_only)} букв). Пробуем PSM 6.")
        raw_text = pytesseract.image_to_string(page_image, lang='rus', config='--psm 6')
           
    return raw_text


def is_valid_financial_table(text: str) -> bool:
    """Проверяет, похож ли текст на заголовок финансовой таблицы."""
    markers = ("наименование показателя", "форма по окуд", "организация", "единица измерения",
               "0710001", "0710002", "0710004", "0710005", "по ОКПО", "Форма по ОКУД", "по ОКЕИ")
    return any(marker in text for marker in markers)


# def detect_report_type(text: str, report_map: dict) -> str | None:
#     """Определяет тип финансового отчета по тексту страницы."""
#     # Быстрые проверки для основных форм
#     if "бухгалтерский" in text and "баланс" in text and report_map["Бухгалтерский баланс"] is None:
#         return "Бухгалтерский баланс"
        
#     if "финансовых" in text and "результатах" in text and report_map["Отчет о финансовых результатах"] is None:
#         return "Отчет о финансовых результатах"
        
#     if "движении" in text and "денежных" in text and report_map["Отчет о движении денежных средств"] is None:
#         return "Отчет о движении денежных средств"

#     # Сложная логика для Пояснений
#     if report_map["Пояснения к бухгалтерскому балансу"] is None:
#         main_forms_found = all([
#             report_map["Бухгалтерский баланс"], 
#             report_map["Отчет о финансовых результатах"], 
#             report_map["Отчет о движении денежных средств"]
#         ])
#         if main_forms_found and "пояснения" in text:
#             stop_words = ("денежных потоков", "чистые активы", "совокупный финансовый", "сальдо денежных")
#             if not any(sw in text for sw in stop_words):
#                 return "Пояснения к бухгалтерскому балансу"
                
#     return None

def detect_report_type(text: str, report_map: dict) -> str | None:
    """
    Определяет тип финансового отчета по тексту страницы.
    Использует поиск по корням слов для защиты от любых ошибок OCR.
    """
    
    # 1. Бухгалтерский баланс (ОКУД 0710001)
    if report_map["Бухгалтерский баланс"] is None:
        if ("бухгалтер" in text and "баланс" in text) or bool(re.search(r'0710001', text)):
            return "Бухгалтерский баланс"
        
    # 2. Отчет о финансовых результатах (ОКУД 0710002)
    if report_map["Отчет о финансовых результатах"] is None:
        if ("финанс" in text and "результат" in text) or bool(re.search(r'0710002', text)):
            return "Отчет о финансовых результатах"
        
    # 3. Отчет о движении денежных средств (ОКУД 0710004)
    if report_map["Отчет о движении денежных средств"] is None:
        if ("движе" in text and "денеж" in text) or bool(re.search(r'0710005', text)):
            return "Отчет о движении денежных средств"

    # 4. Пояснения к бухгалтерскому балансу 
    if report_map["Пояснения к бухгалтерскому балансу"] is None:
        main_forms_found = all([
            report_map["Бухгалтерский баланс"], 
            report_map["Отчет о финансовых результатах"], 
            report_map["Отчет о движении денежных средств"]
        ])
        if main_forms_found and "пояснения" in text:
            stop_words = ("денежных потоков", "чистые активы", "совокупный финансовый", "сальдо денежных")
            if not any(sw in text for sw in stop_words):
                return "Пояснения к бухгалтерскому балансу"
                
    return None


def find_report_pages(doc: fitz.Document, file_name: str, max_pages: int = None) -> dict:
    """Бизнес-логика поиска страниц отчетов (Облегченная версия)."""
    report_map = {
        "Бухгалтерский баланс": None,
        "Отчет о финансовых результатах": None,
        "Отчет о движении денежных средств": None,
        "Пояснения к бухгалтерскому балансу": None
    }    

    logger.info(f"Запуск сканирования для файла: {file_name}")

    
    pages_to_scan = min(max_pages, len(doc)) if max_pages else len(doc)

    for page_idx in range(pages_to_scan):
        page_number = page_idx + 1
        
        try:
            raw_text = extract_text_from_page(doc.load_page(page_idx), doc, page_number)
            clean_text = raw_text.lower()

            # Вынесли проверку структуры
            if not is_valid_financial_table(clean_text) and "пояснения" not in clean_text:
                continue

            # Вынесли классификацию текста
            report_type = detect_report_type(clean_text, report_map)
            
            if report_type:
                report_map[report_type] = page_number
                logger.info(f"[НАЙДЕНО] {report_type} на странице: {page_number}")
                print(f"!!! ПОПЫТКА ЗАПИСИ ({os.path.basename(doc.name)}): {report_type} -> на страницу {page_number}. Было до этого: {report_map[report_type]}")
                                    
                if report_type == "Пояснения к бухгалтерскому балансу":
                    logger.info("[СТОП-МАРКЕР] Разведка завершена досрочно.")
                    break

            if all(val is not None for val in report_map.values()):
                logger.info("Все целевые страницы успешно найдены. Прерываем сканирование.")
                break

        except Exception as e:
            logger.warning(f"Ошибка при обработке страницы {page_number}: {e}")

    return report_map
