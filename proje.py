import re
import time
from datetime import datetime

import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

# ----- تنظیمات -----

CARD_SELECTOR = '[class*="VerticalProductCard--hover"]'
TITLE_SELECTOR = '[class*="VerticalProductCard__productTitle"]'
PRICE_SELECTOR = '[data-testid="price-final"]'

TARGET_COUNT = 100
MAX_BOTTOM_FAILS = 4      # چند بار رسیدن به انتهای صفحه بدون محصول جدید
STEP_PAUSE = 0.8          # مکث بعد از هر قدم اسکرول (ثانیه)
BOTTOM_WAIT = 6           # حداکثر انتظار برای رشد ارتفاع صفحه در انتها

PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

# استخراج همه‌ی کارت‌های موجود در DOM با یک فراخوانی
EXTRACT_JS = """
const [cardSel, titleSel, priceSel] = arguments;
return [...document.querySelectorAll(cardSel)].map(card => {
  const t = card.querySelector(titleSel);
  const p = card.querySelector(priceSel);
  const a = card.tagName === 'A'
    ? card
    : (card.closest('a') || card.querySelector('a[href*="/product/"]'));
  return {
    name: t ? t.innerText.trim() : '',
    price: p ? p.innerText.trim() : '',
    url: a ? a.href : null
  };
});
"""


def price_to_int(text):
    digits = re.sub(r"\D", "", text.translate(PERSIAN_DIGITS))
    return int(digits) if digits else None


def collect(driver, data, seen):
    """کارت‌های موجود در DOM را می‌خواند و تعداد محصولات جدید را برمی‌گرداند"""
    added = 0
    items = driver.execute_script(
        EXTRACT_JS, CARD_SELECTOR, TITLE_SELECTOR, PRICE_SELECTOR
    )

    for item in items:
        if len(data) >= TARGET_COUNT:
            break
        name, price, url = item["name"], item["price"], item["url"]
        if not name or not price:
            continue

        match = re.search(r"/product/(dkp-\d+)", url or "")
        product_id = match.group(1) if match else None

        key = product_id or (name, price)
        if key in seen:
            continue
        seen.add(key)

        data.append({
            "شناسه محصول": product_id,
            "نام محصول": name,
            "قیمت (متن)": price,
            "قیمت (عدد)": price_to_int(price),
            "لینک محصول": url,
            "تاریخ جمع‌آوری": datetime.now().astimezone().isoformat(timespec="seconds"),
        })
        added += 1
        print(len(data), name, price)

    return added


def at_bottom(driver):
    return driver.execute_script(
        "return window.innerHeight + window.scrollY >= document.body.scrollHeight - 50;"
    )


def try_click_load_more(driver):
    """اگر دکمه‌ی «مشاهده بیشتر» وجود داشت کلیک می‌کند"""
    buttons = driver.find_elements(
        By.XPATH, '//button[contains(., "مشاهده بیشتر") or contains(., "نمایش بیشتر")]'
    )
    for button in buttons:
        try:
            driver.execute_script("arguments[0].click();", button)
            print("دکمه‌ی «بیشتر» کلیک شد.")
            return True
        except Exception:
            continue
    return False


service = Service(
    r"C:\Users\Greenrayan.com\Downloads\chromedriver-win64\chromedriver-win64\chromedriver.exe"
)

data = []
seen = set()
bottom_fails = 0
driver = None

try:
    driver = webdriver.Chrome(service=service)
    driver.maximize_window()

    wait = WebDriverWait(driver, 15)

    driver.get("https://www.digikala.com/")

    search_box = wait.until(
        EC.element_to_be_clickable(
            (By.CSS_SELECTOR, '[data-cro-id="searchbox-click"]')
        )
    )
    search_box.click()

    search_input = wait.until(
        EC.element_to_be_clickable(
            (By.XPATH, '//input[@placeholder="جستجو در همه کالاها"]')
        )
    )
    search_input.send_keys("لپ تاپ")
    search_input.send_keys(Keys.ENTER)

    wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, CARD_SELECTOR)))
    time.sleep(2)

    # ----- اسکرول تدریجی و استخراج در هر قدم -----

    while len(data) < TARGET_COUNT:
        collect(driver, data, seen)

        if len(data) >= TARGET_COUNT:
            break

        if not at_bottom(driver):
            # قدم عادی: حدود هفتاد درصد ارتفاع پنجره
            driver.execute_script("window.scrollBy(0, window.innerHeight * 0.7);")
            time.sleep(STEP_PAUSE)
            continue

        # به انتهای صفحه رسیده‌ایم: تکان بالا و پایین برای فعال کردن بارگذاری
        previous_total = len(data)
        old_height = driver.execute_script("return document.body.scrollHeight;")

        try_click_load_more(driver)
        driver.execute_script("window.scrollBy(0, -700);")
        time.sleep(0.8)
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")

        try:
            WebDriverWait(driver, BOTTOM_WAIT).until(
                lambda d: d.execute_script("return document.body.scrollHeight;")
                > old_height
            )
        except TimeoutException:
            pass

        time.sleep(1)
        collect(driver, data, seen)

        if len(data) == previous_total:
            bottom_fails += 1
            print("در انتهای صفحه محصول جدیدی نیامد:", bottom_fails)
            if bottom_fails >= MAX_BOTTOM_FAILS:
                print("به حد مجاز تلاش‌های ناموفق رسید.")
                break
        else:
            bottom_fails = 0

except Exception as error:
    print("خطا رخ داد:", type(error).__name__, error)

finally:
    if driver is not None:
        driver.quit()
    print("مرورگر بسته شد.")

    df = pd.DataFrame(data)
    df.to_csv("laptops.csv", index=False, encoding="utf-8-sig")

    print("تعداد محصولات استخراج‌شده:", len(df))
    print("فایل laptops.csv ذخیره شد.")