"""Execute generated scripts against a tiny fake DOM, not WebView2 or media playback."""
import json
import shutil
import subprocess
import unittest

from parware.media import media_script


@unittest.skipUnless(shutil.which("node"), "Node.js not installed (optional JavaScript unit test)")
class MediaScriptTests(unittest.TestCase):
    def evaluate(self, command, *, href="https://example.test/", clock=123, source="https://example.test/audio", actual_href=None, actual_clock=123, actual_source=None, count=1):
        script = media_script(command, href, None if command == "refresh" else clock,
                              None if command == "refresh" else source)
        setup = {"href": actual_href or href, "clock": actual_clock, "source": actual_source or source, "count": count}
        runner = r'''
const config = JSON.parse(process.argv[1]);
globalThis.location = {href:config.href};
globalThis.performance = {timeOrigin:config.clock};
const player = {currentSrc:config.source, src:config.source, paused:true, currentTime:5, duration:12, volume:0.5, muted:false,
  play(){this.paused=false; return Promise.resolve();}, pause(){this.paused=true;}};
globalThis.document = {title:"Test page", querySelectorAll:()=>Array(config.count).fill(player)};
const result = eval(process.argv[2]);
console.log(JSON.stringify({result, player:{paused:player.paused,currentTime:player.currentTime,volume:player.volume}}));
'''
        result = subprocess.run([shutil.which("node"), "-e", runner, json.dumps(setup), script], capture_output=True, text=True, timeout=10, check=True)
        return json.loads(result.stdout)

    def test_commands_operate_on_the_single_fake_element(self):
        self.assertFalse(self.evaluate("play")["player"]["paused"])
        self.assertEqual(self.evaluate("back")["player"]["currentTime"], 0)
        self.assertEqual(self.evaluate("forward")["player"]["currentTime"], 12)
        self.assertAlmostEqual(self.evaluate("volume_down")["player"]["volume"], .4)
        self.assertEqual(self.evaluate("refresh")["result"]["status"], "ok")

    def test_untrusted_url_and_source_are_quoted_not_executed(self):
        hostile = 'https://example.test/";throw new Error("injected")//'
        hostile_source = 'https://example.test/";throw new Error("source")//'
        result = self.evaluate("play", href=hostile, source=hostile_source)
        self.assertEqual(result["result"]["status"], "ok")
        self.assertFalse(result["player"]["paused"])

    def test_stale_document_source_and_multiple_players_do_not_act(self):
        for options in ({"actual_href": "https://other.test/"}, {"actual_clock": 124},
                        {"actual_source": "https://other.test/audio"}, {"count": 2}, {"count": 0}):
            with self.subTest(options=options):
                result = self.evaluate("play", **options)
                self.assertNotEqual(result["result"]["status"], "ok")
                self.assertTrue(result["player"]["paused"])
