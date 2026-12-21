import datetime
import json
import os
import re
import time
import urllib.parse
import urllib.request


VK_API_VERSION = "5.199"
VK_DOMAIN = os.environ.get("VK_DOMAIN", "persiflage")
VK_API = os.environ["VK_API"]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEWS_DIR = os.path.join(ROOT, "content", "news")
IMAGE_DIR = os.path.join(ROOT, "static", "img", "news")

PAGE_SIZE = 100


def vk_request(method, params):
    params = dict(params)
    params["access_token"] = VK_API
    params["v"] = VK_API_VERSION

    query = urllib.parse.urlencode(params)
    url = "https://api.vk.com/method/{}?{}".format(method, query)

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "advocate34-vk-sync/1.0"}
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        data = json.loads(response.read().decode("utf-8"))

    if "error" in data:
        raise RuntimeError(
            "VK API error: {}".format(data["error"])
        )

    return data["response"]


def safe_slug(value):
    value = value.lower().strip()
    value = re.sub(r"[^а-яёa-z0-9]+", "-", value, flags=re.IGNORECASE)
    value = value.strip("-")
    return value[:80] or "novost"


def yaml_value(value):
    """
    Безопасное значение для front matter FlatPages.
    """
    return json.dumps(str(value), ensure_ascii=False)


def sanitize_body(text):
    """
    Строки из одних дефисов в теле поста превращаем в ***.
    Это та же горизонтальная линия в Markdown.
    """
    return re.sub(r"(?m)^\s*-{3,}\s*$", "***", text)


def normalize_existing_files():
    """
    Разовая конвертация старых новостей:
    убирает --- из front matter (переводит на формат без разделителей)
    и чистит --- в теле статьи.
    """
    for filename in os.listdir(NEWS_DIR):
        if not filename.endswith(".md"):
            continue

        path = os.path.join(NEWS_DIR, filename)
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines(True)

        if not lines or lines[0].strip() != "---":
            continue

        end = None
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                end = i
                break
        if end is None:
            print("Нет закрывающего разделителя: {}".format(path))
            continue

        head = "".join(lines[1:end]).rstrip("\n")
        body = sanitize_body("".join(lines[end + 1:]).lstrip("\n"))

        new_content = head + "\n\n" + body
        with open(path, "w", encoding="utf-8") as f:
            f.write(new_content)
        print("Конвертирован: {}".format(path))


def get_image_url(post):
    """
    Берём фотографию самого большого доступного размера.
    """
    for attachment in post.get("attachments", []):
        if attachment.get("type") != "photo":
            continue

        photo = attachment.get("photo", {})
        sizes = photo.get("sizes", [])

        if sizes:
            return max(
                sizes,
                key=lambda item: item.get("width", 0) * item.get("height", 0)
            ).get("url")

    return None


def download_image(url, filename):
    path = os.path.join(IMAGE_DIR, filename)
    temporary_path = path + ".part"

    if os.path.exists(path) and os.path.getsize(path) > 0:
        return "/static/img/news/{}".format(filename)

    last_error = None

    for attempt in range(1, 4):
        try:
            request = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "advocate34-vk-sync/1.0",
                    "Accept": "image/*"
                }
            )

            with urllib.request.urlopen(request, timeout=120) as response:
                with open(temporary_path, "wb") as output:
                    while True:
                        chunk = response.read(1024 * 256)
                        if not chunk:
                            break
                        output.write(chunk)

            if not os.path.exists(temporary_path):
                raise IOError("Временный файл изображения не создан")

            if os.path.getsize(temporary_path) == 0:
                raise IOError("VK вернул пустое изображение")

            os.replace(temporary_path, path)

            return "/static/img/news/{}".format(filename)

        except Exception as error:
            last_error = error

            if os.path.exists(temporary_path):
                os.remove(temporary_path)

            print(
                "Ошибка загрузки изображения, попытка {}/3: {}".format(
                    attempt,
                    error
                )
            )

            if attempt < 3:
                time.sleep(3 * attempt)

    raise RuntimeError(
        "Не удалось скачать изображение {}: {}".format(
            url,
            last_error
        )
    )


def get_all_posts():
    """
    Загружает все публикации группы страницами по 100 записей.
    """
    posts = []
    offset = 0

    while True:
        response = vk_request("wall.get", {
            "domain": VK_DOMAIN,
            "count": PAGE_SIZE,
            "offset": offset,
            "filter": "owner",
            "extended": 0
        })

        items = response.get("items", [])
        total = response.get("count", 0)

        if not items:
            break

        posts.extend(items)
        offset += len(items)

        print("Получено публикаций: {}/{}".format(
            len(posts),
            total
        ))

        if offset >= total:
            break

    return posts


def create_news_file(post):
    post_id = post["id"]
    text = sanitize_body((post.get("text") or "").strip())
    image_url = get_image_url(post)

    if not text or not image_url:
        return False

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = lines[0] if lines else "Новости адвокатского кабинета"
    title = re.sub(r"\s+", " ", title)[:120]

    slug = "{}-{}".format(safe_slug(title), post_id)
    md_path = os.path.join(NEWS_DIR, slug + ".md")

    if os.path.exists(md_path):
        return False

    published = datetime.datetime.fromtimestamp(
        post["date"]
    ).strftime("%Y-%m-%d")

    image_path = ""
    if image_url:
        try:
            image_path = download_image(
                image_url,
                "vk-{}.jpg".format(post_id)
            )
        except Exception as error:
            print(
                "Пропуск публикации {}: не удалось скачать фото: {}".format(
                    post_id,
                    error
                )
            )
            return False

    description = re.sub(r"\s+", " ", text)[:180]

    # Для открытого сообщества ссылка обычно имеет такой формат.
    owner_id = post.get("owner_id")

    if owner_id:
        source_link = "https://vk.ru/wall{}_{}".format(
            owner_id,
            post_id
        )
    else:
        source_link = "https://vk.ru/{}".format(VK_DOMAIN)

    front_matter = [
        "title: {}".format(yaml_value(title)),
        "date: {}".format(published),
        "description: {}".format(yaml_value(description)),
        "tag: новости",
        "project: VK",
        "platform: ВКонтакте",
        "link: {}".format(source_link),
        "image: {}".format(image_path)
    ]

    # Формат БЕЗ ---: YAML-ключи до первой пустой строки,
    # затем тело статьи. PyYAML не видит второго документа,
    # поэтому ComposerError невозможен в принципе.
    content = "\n".join(front_matter)
    content += "\n\n"
    content += text
    content += "\n\nИсточник: [{}]({})\n".format(
        "ВКонтакте",
        source_link
    )

    with open(md_path, "w", encoding="utf-8") as output:
        output.write(content)

    print("Добавлена новость: {}".format(md_path))
    return True


def main():
    os.makedirs(NEWS_DIR, exist_ok=True)
    os.makedirs(IMAGE_DIR, exist_ok=True)

    normalize_existing_files()

    posts = get_all_posts()
    created = 0

    for post in reversed(posts):
        if create_news_file(post):
            created += 1

    print("Синхронизация завершена. Новых публикаций: {}".format(created))


if __name__ == "__main__":
    main()
