"""Measure rendered text against its effective, composited sRGB background.

WCAG 2.2 contrast: https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html
These targeted checks use 4.5:1 for every size, avoiding borderline size/weight
exceptions. They are not a complete page accessibility audit.
"""

import json
from playwright.sync_api import expect


MEASURE_TEXT = r"""elements => {
    function rgba(value) {
        const parts = value.match(/[-+]?(?:\d*\.\d+|\d+)(?:e[-+]?\d+)?/gi)?.map(Number);
        if (value.startsWith('color(srgb ')) return [...parts.slice(0, 3), parts[3] ?? 1];
        if (value.startsWith('rgb')) return [...parts.slice(0, 3).map(v => v / 255), parts[3] ?? 1];
        throw new Error('Unsupported contrast color: ' + value);
    }
    function over(front, back) {
        const alpha = front[3] + back[3] * (1 - front[3]);
        if (!alpha) return [0, 0, 0, 0];
        return [...front.slice(0, 3).map((v, i) =>
            (v * front[3] + back[i] * back[3] * (1 - front[3])) / alpha), alpha];
    }
    function luminance(color) {
        return color.slice(0, 3).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
            .reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
    }
    return elements.filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden'
                            && e.textContent.trim()).map(e => {
        const style = getComputedStyle(e);
        let foreground = rgba(style.color), background = [0, 0, 0, 0], opacityLayers = [];
        for (let node = e; node; node = node.parentElement) {
            const parent = getComputedStyle(node);
            if (parent.backgroundImage !== 'none') throw new Error('Gradient/image backdrop needs separate contrast analysis');
            const layer = rgba(parent.backgroundColor), opacity = Number(parent.opacity);
            if (opacity !== 1) opacityLayers.push({tag: node.tagName, class: node.className, opacity});
            foreground = over(foreground, layer);
            background = over(background, layer);
            foreground[3] *= opacity;
            background[3] *= opacity;
        }
        foreground = over(foreground, [1, 1, 1, 1]);
        background = over(background, [1, 1, 1, 1]);
        const a = luminance(foreground), b = luminance(background);
        return {text: e.textContent.trim().slice(0, 160), class: e.className,
                ratio: (Math.max(a, b) + .05) / (Math.min(a, b) + .05),
                foreground, background, cssColor: style.color, opacityLayers,
                fontSize: style.fontSize, fontWeight: style.fontWeight};
    });
}"""


def assert_text_contrast(test, locator, name):
    # A busy HTML component is temporarily dimmed by Gradio. Wait for its
    # response, rather than sampling an intermediate panel while it is replaced.
    # Persistent opacity and progress-state styles remain part of the measure.
    expect(locator.locator('xpath=ancestor::div[contains(@class,"html-container") and contains(@class,"pending")]')).to_have_count(0)
    # Gradio fades newly mounted HTML in. Measure the settled text, while still
    # including persistent opacity (for example pending progress labels). Wait
    # for finite transitions instead of arbitrary sleeps or ignoring opacity.
    locator.evaluate_all("""async elements => {
        const nodes = new Set();
        for (const element of elements) for (let node = element; node; node = node.parentElement) nodes.add(node);
        const animations = new Set([...nodes].flatMap(node => node.getAnimations()));
        await Promise.all([...animations]
            .filter(animation => Number.isFinite(animation.effect?.getComputedTiming().endTime))
            .map(animation => animation.finished.catch(() => {})));
    }""")
    measurements = locator.evaluate_all(MEASURE_TEXT)
    test.assertTrue(measurements, f"No visible text was measured for {name}")
    path = test.artifacts / "contrast.json"
    recorded = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    recorded[name] = measurements
    path.write_text(json.dumps(recorded, indent=2, ensure_ascii=False), encoding="utf-8")
    for measurement in measurements:
        test.assertGreaterEqual(measurement["ratio"], 4.5,
                                f"{name}: {measurement['text']!r} has contrast {measurement['ratio']:.4f}:1")
    return measurements
