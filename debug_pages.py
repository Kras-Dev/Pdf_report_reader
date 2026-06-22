import os
import io  
import re
import fitz  
import pytesseract
from PIL import Image, ImageEnhance, ImageFilter
import logging
from pages import extract_text_from_page, is_valid_financial_table, detect_report_type

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORTS_DIR =  os.path.join(BASE_DIR, 'reports')

def debug_page_extraction(pdf_path: str, target_page_number: int) -> None:
    """
    Открывает PDF, берет конкретную страницу (считая с 1), 
    выводит извлеченный текст и показывает результаты проверок.
    """
    if not os.path.exists(pdf_path):
        print(f"Ошибка: Файл не найден по пути {pdf_path}")
        return

    print("\n" + "="*60)
    print(f" ОТЛАДКА: Файл {os.path.basename(pdf_path)} | Страница {target_page_number}")
    print("="*60)

    # Пустая структура для симуляции процесса поиска
    mock_report_map = {
        "Бухгалтерский баланс": None,
        "Отчет о финансовых результатах": None,
        "Отчет о движении денежных средств": None,
        "Пояснения к бухгалтерскому балансу": None
    }

    try:
        with fitz.open(pdf_path) as doc:
            total_pages = len(doc)
            if target_page_number < 1 or target_page_number > total_pages:
                print(f"Ошибка: В документе всего {total_pages} страниц. Запрошена {target_page_number}.")
                return
            
            # Индекс страницы в PyMuPDF начинается с 0
            page_idx = target_page_number - 1
            page = doc.load_page(page_idx)
            
            # 1. Извлекаем текст
            print("[1/4] Запуск извлечения текста (extract_text_from_page)...")
            raw_text = extract_text_from_page(page, doc, target_page_number)
            clean_text = raw_text.lower()
            
            # 2. Показываем сырой текст
            print("\n--- ИЗВЛЕЧЕННЫЙ ТЕКСТ (СИМВОЛОВ: {}) ---".format(len(raw_text)))
            if raw_text.strip():
                print(raw_text)
            else:
                print("<< СТРАНИЦА ПУСТАЯ ИЛИ ТЕКСТ НЕ РАСПОЗНАН >>")
            print("-" * 50)
            
            # 3. Проверяем валидацию структуры таблицы
            print("\n[2/4] Проверка структуры (is_valid_financial_table):")
            has_table_structure = is_valid_financial_table(clean_text)
            has_explanation_word = "пояснения" in clean_text
            
            print(f"  - Содержит маркеры таблицы: {has_table_structure}")
            print(f"  - Содержит слово 'пояснения': {has_explanation_word}")
            
            if not has_table_structure and not has_explanation_word:
                print("  ❌ Результат: Страница будет СБРОШЕНА (вызовется continue)")
            else:
                print("  ✅ Результат: Проверка структуры пройдена, идем к классификации")
                
            # 4. Проверяем классификацию отчета
            print("\n[3/4] Проверка типа отчета (detect_report_type):")
            report_type = detect_report_type(clean_text, mock_report_map)
            
            if report_type:
                print(f"  🎯 Результат: Обнаружен тип отчета -> [{report_type}]")
            else:
                print("  ❓ Результат: Тип отчета НЕ определен (detect_report_type вернул None)")
                
    except Exception as e:
        print(f"🚨 Критическая ошибка во время отладки страницы: {e}")
        import traceback
        traceback.print_exc()
        
    print("="*60 + "\n")
    

file_to_debug = os.path.join(REPORTS_DIR, "Воксис с АЗ_compressed.pdf")

# # Смотрим, почему пропустили 15-ю страницу
# debug_page_extraction(file_to_debug, target_page_number=15)
# print("="*60 + "\n")
# # Смотрим, что заставило код сработать на 68-й странице
# debug_page_extraction(file_to_debug, target_page_number=68)

def get_page_text_by_path(pdf_path: str, page_number: int) -> str:
    """Открывает PDF по пути, извлекает текст со страницы и возвращает его."""
    if not os.path.exists(pdf_path):
        print(f"Ошибка: Файл не найден: {pdf_path}")
        return ""

    try:
        with fitz.open(pdf_path) as doc:
            if page_number < 1 or page_number > len(doc):
                print(f"Ошибка: В файле {os.path.basename(pdf_path)} всего {len(doc)} страниц. Запрошена {page_number}.")
                return ""
            
            page_idx = page_number - 1
            page = doc.load_page(page_idx)
            
            # Возвращаем результат извлечения текста
            return extract_text_from_page(page, doc, page_number)
            
    except Exception as e:
        print(f"Ошибка при чтении текста со страницы {page_number}: {e}")
        return ""

        
extracted_text = get_page_text_by_path(file_to_debug, page_number=15)

# Приводим к нижнему регистру, как это происходит в цикле сканирования
text = extracted_text.lower()

print("\n" + "="*50)
print(" ТЕСТИРОВАНИЕ ВАШЕГО УСЛОВИЯ НА ПОЛУЧЕННОМ ТЕКСТЕ:")
print("="*50)

# Шаг 1: Проверяем первую часть (корень "движе")
check_dvizhe = "движе" in text
print(f"1. Подстрока 'движе' найдена в тексте: {check_dvizhe}  (Ищет в слове 'о’движепии')")

# Шаг 2: Проверяем вторую часть (корень "денеж")
check_denezh = "денеж" in text
print(f"2. Подстрока 'денеж' найдена в тексте: {check_denezh}  (Ищет в слове 'денежных')")

# Шаг 3: Проверяем логическое "И" для корней
check_both_roots = check_dvizhe and check_denezh
print(f"3. Результат ('движе' и 'денеж'): {check_both_roots}")

# Шаг 4: Проверяем регулярку на ОКУД 0710005
import re
check_okud = bool(re.search(r'0710005', text))
print(f"4. Результат регулярки re.search(r'0710005', text): {check_okud}")

# Шаг 5: Итоговый вердикт вашего условия
final_decision = check_both_roots or check_okud
print("-" * 50)
if final_decision:
    print("🎯 ВЕРДИКТ: Условие СОВПАЛО! Метод вернет 'Отчет о движении денежных средств'")
else:
    print("❌ ВЕРДИКТ: Условие НЕ совпало. Будет None.")
print("="*50 + "\n")     
