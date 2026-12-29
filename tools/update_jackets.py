"""新しく出たCDを、クイズに足す。GitHub Actions が毎朝動かす(手でも動く: python tools/update_jackets.py)

1. 超ときめき♡宣伝部の公式サイト(toki-sen.com)の作品一覧から、発売日を過ぎた新しい作品を探す
2. ジャケ写を img に入れる(sin=シングル、al=アルバム、mal=ミニアルバム、dig=配信)
3. ジャケ写の中の文字を見つけてモザイクをかけ、問題用の絵として img/quiz に入れる
4. ゲームが使う軽い絵(jk/q=問題、jk/a=答え)と、作品の一覧(jk/quiz.js)を書き直す

手で直したいとき: img/quiz の絵を入れ替えて python tools/update_jackets.py --build
"""
import datetime, html, io, json, re, sys, time, unicodedata, urllib.parse, urllib.request
from pathlib import Path
from PIL import Image, ImageCms, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent.parent
IMG, QUIZ, LIST = ROOT / 'img', ROOT / 'img' / 'quiz', ROOT / 'jk' / 'quiz.js'
SIZE = 560
# ライブ音源や別バージョンは、新しい作品ではないので入れない
SKIP = re.compile(r'concert|コンサート|ライブ|\blive\b|first take|special edition|remix|\bver\.', re.I)
KIND = {'single': 'sin', 'album': 'al', 'mini album': 'mal', 'mini-album': 'mal', 'ep': 'mal', 'digital': 'dig'}


def get(url):
    url = urllib.parse.quote(url, safe=":/?&=%#+~,;@!$'()*")
    for wait in (3, 10, 0):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; jacket-updater/1.0)'}), timeout=30) as r:
                return r.read()
        except OSError:
            if not wait:
                raise
            time.sleep(wait)


def text(s):
    return html.unescape(re.sub(r'<[^>]+>', '', s)).strip()


def official():
    page = get('https://toki-sen.com/discography').decode('utf-8')
    for item in page.split('class="music-list-item"')[1:]:
        link, date, cat, image = re.search(r'<h3><a href="(/musics/\d+)">(.*?)</a>', item, re.S), re.search(r'datetime="([\d-]+)"', item), re.search(r'music-category">(.*?)</div>', item, re.S), re.search(r'<img[^>]* src="([^"]+)"', item)
        if link and date and cat and image:
            yield {'id': link[1], 'title': text(link[2]), 'date': date[1], 'kind': KIND.get(text(cat[1]).lower()), 'image': urllib.parse.urljoin('https://toki-sen.com', html.unescape(image[1]))}


def plain(name):
    return re.sub(r'[\W_]', '', unicodedata.normalize('NFKC', name)).lower()


def picture(src):
    im = Image.open(src)
    icc = im.info.get('icc_profile')
    im = im.convert('RGBA') if im.mode in ('RGBA', 'LA', 'P') else im
    if icc and im.mode in ('RGB', 'RGBA', 'CMYK'):
        try:
            im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile('sRGB'), outputMode='RGBA' if im.mode == 'RGBA' else 'RGB')
        except ImageCms.PyCMSError:
            pass
    im = im.convert('RGBA')
    im = Image.alpha_composite(Image.new('RGBA', im.size, 'white'), im).convert('RGB')
    z = min(1000, *im.size)
    return ImageOps.fit(im, (z, z), Image.LANCZOS)


def hide(im, more=()):
    """文字のある所を見つけて、モザイクをかける。more は手で足す四角(左, 上, 右, 下。0〜1)"""
    import numpy as np
    from rapidocr import RapidOCR
    find = RapidOCR(params={'Det.box_thresh': .25, 'Det.thresh': .2, 'Det.unclip_ratio': 1.8, 'Global.log_level': 'error'})
    mask, size, blocks = Image.new('L', im.size), im.width, 26
    draw = ImageDraw.Draw(mask)
    for z in (480, 900, 1280):  # 大きい文字も小さい文字も見つかるように、大きさを変えて3回見る
        boxes = find(np.asarray(im.resize((z, z), Image.LANCZOS))[:, :, ::-1], use_det=True, use_cls=False, use_rec=False).boxes
        for b in [] if boxes is None else boxes:
            draw.polygon([(float(x) * size / z, float(y) * size / z) for x, y in b], fill=255)
    for a in more:
        draw.rectangle([v * size for v in a], fill=255)
    mask = mask.resize((blocks * 6, blocks * 6), Image.BOX).filter(ImageFilter.MaxFilter(5))  # 少し広めにかくす
    # モザイクのマス目にそろえる
    mask = mask.resize((blocks * 2, blocks * 2), Image.BOX).point(lambda v: 255 if v > 60 else 0).resize(im.size, Image.NEAREST)
    rough = im.resize((blocks, blocks), Image.BOX).resize(im.size, Image.NEAREST)
    return Image.composite(rough, im, mask)


def source(folder, stem):
    return next((p for p in sorted(folder.glob(stem + '.*'))), None)


def build(items):
    keep = set()
    for r in items:
        for folder, out in ((QUIZ, 'q'), (IMG, 'a')):
            to = ROOT / 'jk' / out / f"{r['f']}.webp"
            keep.add(to)
            src = source(folder, r['f'])
            if not to.exists() or '--build' in sys.argv:
                to.parent.mkdir(parents=True, exist_ok=True)
                picture(src).resize((SIZE, SIZE), Image.LANCZOS).save(to, 'WEBP', quality=82, method=6)
    LIST.write_text('/* クイズに出る作品の一覧。tools/update_jackets.py が作る。f=絵の名前 t=題名 d=発売日 k=種類 */\nself.JQ = [\n' + ',\n'.join(json.dumps(r, ensure_ascii=False) for r in items) + '\n];\n', encoding='utf-8', newline='\n')


def load():
    return json.loads(LIST.read_text(encoding='utf-8').split('self.JQ =', 1)[1].strip().rstrip(';'))


def main():
    items = load()
    if '--build' in sys.argv:
        build(items)
        return 0
    found = [r for r in official() if r['kind']]
    if not found:
        raise SystemExit('1つも読めない。公式サイトの作りが変わったかもしれない')
    today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date().isoformat()
    since = max(r['d'] for r in items if len(r['d']) == 10)
    have, failed, added = {(r['k'], plain(r['t'])) for r in items}, 0, 0
    # 遅れて一覧に載る作品も拾えるように、少し前からさかのぼって見る
    since = (datetime.date.fromisoformat(since) - datetime.timedelta(days=60)).isoformat()
    for r in sorted(found, key=lambda r: r['date']):
        kind = r['kind']
        if not since < r['date'] <= today or SKIP.search(r['title']) or (kind, plain(r['title'])) in have:
            continue
        try:
            im = picture(io.BytesIO(get(r['image'])))
            quiz = hide(im)
        except Exception as e:  # 絵を取れない、文字を探せないときは入れない。題名が見えたまま出すより、次の日にやり直す
            print(f"{r['title']} を足せなかった({e})")
            failed += 1
            continue
        no = max([int(i['f'].split('-')[1]) for i in items if i['k'] == kind] or [0]) + 1
        f = f'{kind}-{no}'
        im.save(IMG / f'{f}.jpg', quality=90)
        quiz.save(QUIZ / f'{f}.jpg', quality=90)
        items.append({'f': f, 't': r['title'], 'd': r['date'], 'k': kind})
        have.add((kind, plain(r['title'])))
        added += 1
        print(f"追加 {f} {r['date']} {r['title']}")
    if added:
        build(items)
    else:
        print(f'新しいCDなし({len(items)}枚)')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
