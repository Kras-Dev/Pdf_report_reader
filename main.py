import os
import time
import psutil
import fitz
from concurrent.futures import ProcessPoolExecutor, as_completed  
from tqdm import tqdm  
from pages import find_report_pages

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORTS_DIR =  os.path.join(BASE_DIR, 'reports')
# Получаем количество ЧЕСТНЫХ физических ядер (без учета Hyper-Threading)
physical_cores = psutil.cpu_count(logical=False) or 1
# Задаем формулу: физические ядра минус 1 (но не меньше 1 процесса)
max_workers = max(1, physical_cores - 1)

def get_total_pages_with_fitz(pdf_path: str) -> int | None:
    """Быстрое получение количества страниц штатными средствами Fitz."""
    try:
        with fitz.open(pdf_path) as doc:
            return len(doc)
    except Exception as e:
        print(f"Критическая ошибка чтения структуры PDF: {e}")
        return None
    
def process_single_file(pdf_file: str, directory_path: str) -> tuple[str, dict | str, float]:
    """Функция обработки одного файла, которая выполняется в отдельном процессе."""
    pdf_path = os.path.join(directory_path, pdf_file)
    start_file_time = time.perf_counter()
    
    try:
        # Открываем файл ОДИН раз внутри целевого процесса
        with fitz.open(pdf_path) as doc:
            total_pages = len(doc)
            
            # Передаем сам открытый объект doc вместо строки пути
            result = find_report_pages(doc, pdf_file, max_pages=total_pages)
            
        file_duration = time.perf_counter() - start_file_time
        return pdf_file, result, file_duration
    except Exception as e:
        file_duration = time.perf_counter() - start_file_time
        return pdf_file, f"Ошибка: {e}", file_duration


def process_all_pdf_files_parallel(directory_path: str) -> None:
    if not os.path.exists(directory_path):
        print(f"Ошибка: директория не найдена: {directory_path}")
        return

    pdf_files = [f for f in os.listdir(directory_path) if f.lower().endswith('.pdf')]
    if not pdf_files:
        print(f"В директории {directory_path} не найдено PDF‑файлов.")
        return
    
    print(f"Найдено PDF‑файлов: {len(pdf_files)}")
    print(f"Запуск параллельной обработки на {max_workers} ядрах процессора...")
    print("-" * 50)
    
    start_total_time = time.perf_counter()

    # Сюда мы будем собирать результаты, чтобы вывести их в конце
    # и не «рвать» анимацию прогресс-бара постоянными print() в процессе работы
    final_results = []
    
    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        # 1. Отправляем все задачи в пул (они начинают выполняться параллельно)
        future_to_pdf = {
            executor.submit(process_single_file, pdf_file, directory_path): pdf_file 
            for pdf_file in pdf_files
        }
        
        # 2. Оборачиваем генератор as_completed в tqdm для вывода прогресса
        #    desc — текст перед полосой, total — общее количество файлов
        with tqdm(total=len(pdf_files), desc="Обработка PDF", unit="файл") as pbar:
            for future in as_completed(future_to_pdf):
                try:
                    # Забираем результат готового файла
                    pdf_file, result, file_duration = future.result()
                    final_results.append((pdf_file, result, file_duration))
                except Exception as exc:
                    failed_pdf = future_to_pdf[future]
                    final_results.append((failed_pdf, f"Процесс завершился сбоем: {exc}", 0.0))
                
                # Обновляем прогресс-бар 
                pbar.update(1)
            
    # 3. Красивый финальный вывод отчета после того, как прогресс-бар дошел до 100%
    print("\n" + "="*50)
    print(" ДЕТАЛЬНЫЙ ОТЧЕТ ПО ФАЙЛАМ:")
    print("="*50)
    
    for pdf_file, result, file_duration in final_results:
        print(f"\nРезультаты для {pdf_file}:")
        if isinstance(result, str):
            print(f"  {result}")
        else:
            for report_name, page in result.items():
                page_str = f"Страница {page}" if page is not None else "Не найден"
                print(f"  {report_name}: {page_str}")
        
                
        print(f"Время обработки файла: {file_duration:.2f} сек.")
        print("-" * 30)
            
    total_duration = time.perf_counter() - start_total_time
    print(f"\n[ГОТОВО] Все файлы обработаны параллельно.")
    print(f"Общее время выполнения сессии: {total_duration:.2f} сек.")
    
    

def main():
    if not os.path.exists(REPORTS_DIR):
        print(f"Папка с отчетами не найдена. Создаю директорию: {REPORTS_DIR}")
        os.makedirs(REPORTS_DIR)
        return
    process_all_pdf_files_parallel(REPORTS_DIR)

if __name__ == "__main__":
    main()