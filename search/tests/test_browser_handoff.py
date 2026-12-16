"""JS handoff tests with a DOM stub; these do not verify WebView2 rendering."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path
from urllib.parse import urlencode


@unittest.skipUnless(shutil.which('node'), 'Node.js unavailable')
class BrowserHandoffTests(unittest.TestCase):
    def execute(self, query, language, mode):
        source = Path('search/static/app.js').read_text(encoding='utf-8')
        program = r'''
const vm = require('node:vm');
const source = process.argv[1], search = process.argv[2], mode = process.argv[3];
class Element {
 constructor(){this.children=[];this.value='';this.dataset={};this.textContent='';this.hidden=true;this.disabled=false;}
 append(...nodes){this.children.push(...nodes)}
 replaceChildren(){this.children=[]}
 setAttribute(){}
 requestSubmit(){this.onsubmit({preventDefault(){}})}
}
const elements = {}; for (const key of ['locale','query','form','suggestions','filter','type','prev','next','results','state','list','page']) elements[key]=new Element();
elements.type.value='page';
const document = {documentElement:{},getElementById:id=>elements[id],querySelectorAll:()=>[],createElement:()=>new Element(),createTextNode:t=>({textContent:t})};
const requests=[];
async function fetch(url){requests.push(url);if(mode==='error')throw Error('unavailable');return {ok:true,json:async()=>({total:mode==='empty'?0:1,results:mode==='empty'?[]:[{url:'https://example.test/',title:'Result',snippet:'hello',matches:[]}]})}}
vm.runInNewContext(source,{document,location:{search},URL,URLSearchParams,AbortController,fetch,setTimeout,clearTimeout,console});
setTimeout(()=>console.log(JSON.stringify({requests,state:elements.state.textContent,count:elements.list.children.length,lang:document.documentElement.lang,dir:document.documentElement.dir,query:elements.query.value})),20);
'''
        search = '?' + urlencode({'q': query, 'lang': language})
        result = subprocess.run(['node', '-e', program, source, search, mode], text=True, capture_output=True, check=True, timeout=5)
        return json.loads(result.stdout)

    def test_initial_query_is_sent_as_data_in_arabic_and_english(self):
        for language, query in [('en', 'hello world'), ('ar', 'محرك Python & test')]:
            with self.subTest(language=language):
                result = self.execute(query, language, 'ok')
                self.assertEqual(result['query'], query)
                self.assertEqual(result['count'], 1)
                self.assertEqual(len(result['requests']), 1)
                from urllib.parse import parse_qs, urlsplit
                self.assertEqual(parse_qs(urlsplit(result['requests'][0]).query)['q'], [query])
                if language == 'ar': self.assertEqual((result['lang'], result['dir']), ('ar', 'rtl'))

    def test_empty_and_failed_api_have_clear_status(self):
        self.assertIn('No results', self.execute('unknown word', 'en', 'empty')['state'])
        self.assertIn('unavailable', self.execute('query', 'en', 'error')['state'])
