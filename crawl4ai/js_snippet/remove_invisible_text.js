/**
 * Blank the text that a person looking at the page cannot see, so that it does
 * not end up in the HTML, the markdown or an LLM prompt.
 *
 * Only text is blanked. Elements, links and attributes stay, so selectors keep
 * working. The original text is kept in window.__crawl4aiInvisibleText, so the
 * live page can be put back after the capture (a session may show it later).
 *
 * Returns the number of blanked text nodes.
 */
(() => {
    const FAR_AWAY = -5000; // px, for example left: -9999px. Carousel slides stay closer
    const NOT_TEXT = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT']); // the scraper drops these later
    const styles = new Map();
    const covered = new Map();

    const styleOf = (el) => {
        if (!styles.has(el)) styles.set(el, getComputedStyle(el));
        return styles.get(el);
    };
    const parentOf = (el) => el.assignedSlot || el.parentElement || el.getRootNode().host || null;

    // Many sites start their sections see-through and fade them in while the
    // person scrolls. That is real content, so it does not count as invisible.
    const willFadeIn = (style) => [style.transform, style.translate, style.scale, style.animationName]
        .some((value) => value && value !== 'none')
        || style.transitionDuration.split(',').some((time) => parseFloat(time) > 0)
        || style.willChange.includes('opacity');

    // Opacity and a clipped, empty box also hide everything inside the element.
    const isCovered = (el) => {
        if (!el || el === document.body) return false;
        if (!covered.has(el)) {
            const style = styleOf(el);
            const noRoom = style.overflowX !== 'visible' && style.display !== 'inline'
                && style.display !== 'contents' && (el.clientWidth <= 1 || el.clientHeight <= 1);
            const seeThrough = parseFloat(style.opacity) === 0 && !willFadeIn(style);
            covered.set(el, seeThrough || noRoom || isCovered(parentOf(el)));
        }
        return covered.get(el);
    };

    const isInvisible = (node, el) => {
        // The browser itself draws a text box, the choices of a <select> and the
        // arrow of a closed <details>. A person can see or open the text in them.
        const widget = el.closest('textarea, select, details:not([open])');
        if (widget) return !widget.checkVisibility({ visibilityProperty: true }) || isCovered(widget);
        if (styleOf(el).visibility !== 'visible') return true;
        const range = document.createRange();
        range.selectNodeContents(node);
        const boxes = [...range.getClientRects()];
        // No box: display: none. Boxes without a size: font-size: 0
        if (!boxes.some((box) => box.width > 1 && box.height > 1)) return true;
        const leftToRight = getComputedStyle(document.documentElement).direction === 'ltr';
        if (boxes.every((box) => box.bottom + scrollY < FAR_AWAY
            || (leftToRight && box.right + scrollX < FAR_AWAY))) return true;
        return isCovered(el);
    };

    const found = [];
    const search = (root, inTemplate = false) => {
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            if (node.nodeType === Node.ELEMENT_NODE) {
                if (node.shadowRoot) search(node.shadowRoot, inTemplate);
                if (node.tagName === 'TEMPLATE') search(node.content, true); // never shown
                continue;
            }
            const el = node.parentElement || root.host;
            if (!node.data.trim() || (el && NOT_TEXT.has(el.tagName))) continue;
            if (inTemplate || (el && isInvisible(node, el))) {
                found.push([node, node.data]);
            }
        }
    };

    window.__crawl4aiInvisibleText = found;
    const body = document.body;
    // A page that hides its whole body is still loading (or a frameset): leave it alone.
    if (!body || !body.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return 0;
    search(body);
    found.forEach(([node]) => { node.data = ''; });
    return found.length;
})
