"""Network-free regressions for publication clocks, backward paging and retry safety."""
import json
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch
from collections import Counter
import requests

from scripts import relay_history as h

ANCHOR=datetime(2026,12,17,8,30,tzinfo=timezone.utc)
NOW=ANCHOR+timedelta(hours=8)
SECRET='testing-private-string'


def bbc_url(i):
    return 'https://www.bbc.co.uk/news/articles/c0000000000'+str(i)


def bbc_html(i, published='2026-12-17T05:10:19.234Z'):
    item={'@type':'NewsArticle','headline':SECRET+str(i),'datePublished':published,
          'dateModified':'2026-12-17T07:05:03Z'}
    return ('<html><script type="application/ld+json">'+json.dumps(item)+'</script>'
            '<article><div data-component="text-block"><p>'+SECRET*15+
            '</p><p>'+SECRET*14+'</p></div></article></html>').encode()


def bbc_page(ids, page=2):
    return ('<main><ol>'+''.join('<li><a href="'+bbc_url(i)+'">item</a></li>' for i in ids)+
            '</ol><a href="?page='+str(page)+'">next</a></main>').encode()


def sina_url(i):
    return 'https://finance.sina.com.cn/roll/2026-12-17/doc-i'+str(i)+'.shtml'


def sina_html(i, pub='2026-12-17 16:00:00'):
    return (f'<meta name="pub_date" content="{pub}"><h1>'+SECRET+str(i)+
            '</h1><div id="artibody"><p>'+SECRET*6+'</p></div>').encode()


class TestHistory(TestCase):
    def setUp(self):
        self.enterContext(patch.object(h,'now',return_value=NOW))

    def test_sina_strict_cursor_and_timestamp_ties(self):
        ts=int(ANCHOR.timestamp())-10
        def get(url):
            if url.startswith(h.sina.FEED_URL):
                data=[dict(ctime=t,url=sina_url(i)) for i,t in enumerate((ts,ts,ts-10,ts-30))]
                return json.dumps({'result':{'data':data}}).encode(),url
            return sina_html(url[-7]),url
        with patch.object(h.Public,'get',side_effect=get):
            a,_,st=h.capture_history('sina',ANCHOR,{},1)
            frozen=json.dumps(st)
            b,meta,st2=h.capture_history('sina',ANCHOR+timedelta(hours=12),st,2)
        self.assertEqual(st['before'],ts+1)
        self.assertEqual(st2['before'],ts-9)
        self.assertEqual(frozen,json.dumps(st))
        self.assertEqual([x['url'] for x in a+b],[sina_url(i) for i in range(3)])
        self.assertEqual(a[0]['publish_time'],'2026-12-17T08:00:00Z')
        self.assertEqual(a[0]['crawl_time'],h.iso(NOW))
        self.assertNotIn(SECRET,json.dumps([meta,st2]))
        self.assertNotIn('https:',json.dumps(st2))

    def test_bbc_page_progress_shifting_items_and_original_clock(self):
        def get(url):
            if '?page=' in url:
                return (bbc_page([1,2]) if url.endswith('1') else bbc_page([2,3])),url
            return bbc_html(url[-1]),url
        with patch.object(h.Public,'get',side_effect=get):
            a,_,st=h.capture_history('bbc',ANCHOR,{},2)
            b,meta,st2=h.capture_history('bbc',ANCHOR,st,3)
        self.assertEqual([x['url'] for x in a+b],[bbc_url(i) for i in (1,2,3)])
        self.assertEqual(a[0]['publish_time'],'2026-12-17T05:10:19.234000Z')
        self.assertEqual(a[0]['updated_time'],'2026-12-17T07:05:03Z')
        self.assertTrue(st2['done'])
        self.assertEqual(st2['page'],2)
        self.assertNotIn(SECRET,json.dumps([meta,st2]))

    def test_temporary_failure_and_access_denial_do_not_consume_article(self):
        def broken(url):
            if '?page=' in url:
                return bbc_page([1,2]),url
            if url==bbc_url(2):
                raise h.Hold('http_403',3600)
            return bbc_html(1),url
        with patch.object(h.Public,'get',side_effect=broken):
            rows,stats,st=h.capture_history('bbc',ANCHOR,{},2)
        self.assertEqual(len(rows),1)
        self.assertEqual(stats['error'],'http_403')
        self.assertNotIn(h.digest(bbc_url(2)),st['recent'])
        with patch.object(h.Public,'get') as mock:
            self.assertEqual(h.capture_history('bbc',ANCHOR,st,2)[1]['error'],'cooldown')
            mock.assert_not_called()
        def ok(url):
            if '?page=' in url:
                return bbc_page([1,2]),url
            return bbc_html(2),url
        with patch.object(h,'now',return_value=NOW+timedelta(hours=2)),patch.object(h.Public,'get',side_effect=ok):
            after,_,state=h.capture_history('bbc',ANCHOR,st,1)
        self.assertEqual(after[0]['url'],bbc_url(2))
        self.assertIsNone(state['not_before'])
        with patch.object(h.Public,'get',side_effect=requests.Timeout(SECRET)):
            _,stats,st3=h.capture_history('bbc',ANCHOR,state,2)
        self.assertEqual(st3['recent'],state['recent'])
        self.assertNotIn(SECRET,json.dumps([stats,st3]))

    def test_no_title_only_or_live_overlap(self):
        def get(url):
            if '?page=' in url:
                return bbc_page([1,2,3],1),url
            if url==bbc_url(1):
                return b'<article><p>heading only</p></article>',url
            if url==bbc_url(2):
                return bbc_html(2,h.iso(ANCHOR)).replace(b'07:05:03',b'10:00:00'),url
            return bbc_html(3),url
        with patch.object(h.Public,'get',side_effect=get):
            rows,stats,st=h.capture_history('bbc',ANCHOR,{},10)
        self.assertEqual([r['url'] for r in rows],[bbc_url(3)])
        self.assertEqual(stats['counts']['headline_only'],1)
        self.assertEqual(stats['counts']['outside'],1)
        self.assertTrue(st['done'])
        self.assertIsNone(h.article('sina',sina_html(0,'2026-12-17'),sina_url(0),ANCHOR))

    def test_hosts_robots_boundaries_and_pacing(self):
        client=h.Public('bbc',Counter())
        with patch.object(client,'request',return_value=(b'User-agent: *\nDisallow: /news',None)):
            with self.assertRaises(h.Hold):
                client.get(bbc_url(0))
        for url in ('https://evil.invalid','http://www.bbc.co.uk','https://user@www.bbc.com'):
            self.assertFalse(h.allowed('bbc',url))
        self.assertEqual(h.delay(429,'7300'),7300)
        self.assertGreaterEqual(h.PAUSE,2)
        with self.assertRaises(ValueError):
            h.capture_history('sina',ANCHOR.replace(tzinfo=None),{},2)
        with self.assertRaises(ValueError):
            h.capture_history('ft',ANCHOR,{},2)
