import sys, json, os
import re
from flask import Flask, render_template, jsonify, Response
from flask_flatpages import FlatPages, pygments_style_defs
from flask_frozen import Freezer

DEBUG = False
FLATPAGES_AUTO_RELOAD = DEBUG
FLATPAGES_EXTENSION = '.md'
FLATPAGES_ROOT = 'content'
POST_DIR = 'posts'
NEWS_DIR = 'news'
PORT_DIR = 'portfolio'

# Ленивая регулярка метаданных: берёт ТОЛЬКО первую пару --- ...
# Лишние --- в теле статьи больше не ломают YAML (ошибка ComposerError).
FLATPAGES_META_RE = re.compile(
    br'\A(?:---\r?\n(.*?)\r?\n---\r?\n)?',
    re.DOTALL
)

app = Flask(__name__)
flatpages = FlatPages(app)
freezer = Freezer(app)
app.config.from_object(__name__)


def get_cards(flatpages, port_dir):
    cards = []
    for card in flatpages:
        if card.path.startswith(port_dir + '/'):  # Проверяем начало пути с учетом '/'
            order = card.meta.get('order', float('inf'))
            cards.append((order, card))
    cards.sort(key=lambda x: x[0])
    return [card for _, card in cards]

@app.route("/")
def index():
    posts = [p for p in flatpages if p.path.startswith(POST_DIR)]
    posts.sort(key=lambda item: item['date'], reverse=True)
    cards = get_cards(flatpages, PORT_DIR)   
    with open('settings.txt', encoding='utf8') as config:
        data = config.read()
        settings = json.loads(data)
    tags = set()
    for p in flatpages:
        t = p.meta.get('tag')
        if t:
            tags.add(t.lower())

    return render_template('index.html', posts=posts, cards=cards, bigheader=True, **settings, tags=tags)


@app.route('/posts/<name>/')
def post(name):
    path = '{}/{}'.format(POST_DIR, name)
    post = flatpages.get_or_404(path)
    return render_template('post.html', post=post)

@app.route('/news/')
def news():
    news_items = [
        item for item in flatpages
        if item.path.startswith(NEWS_DIR + '/')
    ]

    news_items.sort(
        key=lambda item: item.meta.get('date', ''),
        reverse=True
    )

    return render_template('news.html', news_items=news_items)


@app.route('/news/<name>/')
def news_item(name):
    item = flatpages.get_or_404(
        '{}/{}'.format(NEWS_DIR, name)
    )
    return render_template('news_item.html', item=item)


@app.route('/portfolio/<name>/')
def card(name):
    """
    Карточка партнёра (портфолио).
    """
    path = '{}/{}'.format(PORT_DIR, name)
    card_obj = flatpages.get_or_404(path)
    return render_template('card.html', card=card_obj)


@app.route('/calculator/alimony/')
def calculator_alimony():
    """
    Калькулятор алиментов и неустойки по алиментам.
    Пока без сложной математики: считаем по базовым правилам.
    """
    # breadcrumbs для микроразметки, если нужно
    breadcrumb_items = [
        {"name": "Главная", "url": "https://advocate34.ru/"},
        {"name": "Калькулятор алиментов и неустойки", "url": "https://advocate34.ru/calculator/alimony/"}
    ]
    return render_template(
        'calculator_alimony.html',
        breadcrumb_items=breadcrumb_items
    )


@app.route('/pygments.css')
def pygments_css():
    return pygments_style_defs('monokai'), 200, {'Content-Type': 'text/css'}


@app.route('/chatbot_scenario')
def chatbot_scenario():
    with open('static/data/chatbot_texts.json', encoding='utf8') as f:
        data = json.load(f)
    return jsonify(data)


@app.route('/robots.txt')
def robots_txt():
    return (
        "User-agent: *\n"
        "Disallow:\n"
        "Sitemap: https://advocate34.ru/sitemap.xml\n",
        200,
        {'Content-Type': 'text/plain'}
    )

@app.route('/sitemap.xml')
def sitemap():
    from flask import Response
    from xml.sax.saxutils import escape

    base_url = "https://advocate34.ru"

    urls = [
        {
            "loc": base_url + "/",
            "changefreq": "weekly",
            "priority": "1.0"
        },
        {
            "loc": base_url + "/calculator/alimony/",
            "changefreq": "monthly",
            "priority": "0.9"
        }
    ]

    posts = [p for p in flatpages if p.path.startswith(POST_DIR)]
    for post in posts:
        urls.append({
            "loc": base_url + "/posts/" + post.path.replace(POST_DIR + '/', '') + "/",
            "changefreq": "monthly",
            "priority": "0.7"
        })
    urls.append({
        "loc": base_url + "/news/",
        "changefreq": "daily",
        "priority": "0.9"
    })

    news_items = [
        item for item in flatpages
        if item.path.startswith(NEWS_DIR + '/')
    ]

    for item in news_items:
        urls.append({
            "loc": base_url + "/news/" + item.path.replace(
                NEWS_DIR + '/',
                ''
            ) + "/",
            "changefreq": "monthly",
            "priority": "0.7"
        })

    cards = get_cards(flatpages, PORT_DIR)

    for card in cards:
        urls.append({
            "loc": base_url + "/portfolio/" + card.path.replace(PORT_DIR + '/', '') + "/",
            "changefreq": "monthly",
            "priority": "0.8"
        })

    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for url in urls:
        xml.append("  <url>")
        xml.append(f"    <loc>{escape(url['loc'])}</loc>")
        xml.append(f"    <changefreq>{url['changefreq']}</changefreq>")
        xml.append(f"    <priority>{url['priority']}</priority>")
        xml.append("  </url>")
    xml.append('</urlset>')
    return Response('\n'.join(xml), mimetype='application/xml')

@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html'), 404


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        freezer.freeze()
    else:
        port = int(os.environ.get("PORT", "8080"))
        app.run(host="0.0.0.0", port=port, debug=DEBUG)
