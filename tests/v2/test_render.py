import unittest

from viral.render import RenderSpec, build_command, build_video_filter, escape_filter_path


class TestRender(unittest.TestCase):
    def spec(self, **kwargs) -> RenderSpec:
        base = dict(
            input_path="/tmp/in video.mp4",
            output_path="/tmp/out.mp4",
            start_s=10.5,
            end_s=44.0,
        )
        base.update(kwargs)
        return RenderSpec(**base)

    def test_command_is_single_pass(self):
        cmd = build_command(self.spec(), ffmpeg_bin="ffmpeg")
        self.assertEqual(cmd[0], "ffmpeg")
        self.assertIn("-ss", cmd)
        self.assertIn("10.500", cmd)
        self.assertIn("33.500", cmd)
        self.assertIn("-c:v", cmd)
        self.assertIn("libx264", cmd)
        # exactly one input
        self.assertEqual(cmd.count("-i"), 1)

    def test_audio_loudnorm(self):
        cmd = build_command(self.spec())
        af = cmd[cmd.index("-af") + 1]
        self.assertIn("loudnorm", af)
        self.assertIn("-14", af)

    def test_video_filter_reframes_to_vertical(self):
        vf = build_video_filter(self.spec())
        self.assertIn("scale=1080:1920", vf)
        self.assertIn("crop=1080:1920", vf)
        self.assertIn("setsar=1", vf)

    def test_subtitles_are_escaped_and_included(self):
        vf = build_video_filter(self.spec(subtitle_path="/tmp/my subs:1.ass"))
        self.assertIn("subtitles=", vf)
        self.assertIn("\\:", vf)
        self.assertNotIn("my subs:1.ass", vf)

    def test_escape_filter_path(self):
        escaped = escape_filter_path("/tmp/a:b c.ass")
        self.assertIn("\\:", escaped)


if __name__ == "__main__":
    unittest.main()
