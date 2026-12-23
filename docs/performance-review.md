# Performance and memory

## Repeated lookups

The following measurements compare the same dictionary collection and saved display preferences before and after the renderer changes. Both runs used Qt WebEngine offscreen on Linux. Each run made six passes over the six queries below, cleared the search and waited approximately nine seconds. The final five passes supply the warm medians.

| Process after clearing the query | Before | After |
| --- | ---: | ---: |
| Qt application | 220.4 MiB | 227.1 MiB |
| Main web renderer | 1,012.4 MiB | 149.3 MiB |
| Sum of these two processes | 1,232.8 MiB | 376.4 MiB |

Values are proportional set size (PSS) from Linux `/proc/PID/smaps_rollup`. PSS divides shared pages among processes. A desktop monitor may group additional processes or use a different metric. The table excludes the optional overlay, model workers, other Qt helpers and GPU allocations.

| Query | Result rows | Warm second frame before | Warm second frame after |
| --- | ---: | ---: | ---: |
| 先生 | 28 | 58.7 ms | 58.9 ms |
| 読む | 14 | 60.5 ms | 60.2 ms |
| 瞬く | 45 | 69.7 ms | 59.8 ms |
| あ | 280 | 255.8 ms | 69.0 ms |
| せ | 261 | 248.6 ms | 68.5 ms |
| そう | 246 | 189.1 ms | 66.7 ms |

The timer starts immediately before submitting a search to the app. It ends at the second animation-frame callback after the results have entered the document. It includes the application round trip and initial rendering work. The typing delay and physical display latency are outside this measurement. Small timing differences can fall within normal run-to-run variation.

A second stress run made 66 searches, opened Stats, Settings and Screen OCR 88 times each and posted 1,500 simulated capture updates. After clearing the search, the application settled at 236.5 MiB and its renderer at 184.2 MiB. A separate history test scrolled through 4,800 entries and back. Closing history returned the document to its initial 169 elements.

## What remains in memory

- **Search.** Indexed prefix and exact lookups run in workers. The row cache is bounded by 128 entries and about 16 MiB. A separate rendered-definition cache is bounded by 512 entries and about 8 MiB. File, WAL and journal changes invalidate cached results. Repeated searches keep both caches warm.
- **Results.** The renderer inserts the first 12 entries immediately. Entries farther down the page stay as markup until they approach the viewport. The original order and 40-row limit per dictionary are unchanged.
- **History and statistics.** Search history keeps page-sized placeholders for distant results. Stats reuses heatmap cells. Navigating to a different page avoids constructing the complete Settings form first.
- **Images.** Split tabs share the main background. Closing the side pane releases its image after the slide finishes. Closing the window to the tray pauses both slideshows. After ten seconds without an active OCR session, the app can release its web page and avatar, then restore them on reopening.
- **Idle time.** Closing or replacing a view schedules a best-effort collection of unreachable web objects. The app waits for an idle period after input and spaces collections at least six seconds apart. Set `UKIJITEN_IDLE_GC=0` before launch to compare with the engine's default scheduling. Existing custom Chromium JavaScript flags take precedence.
- **OCR.** Models load in a worker on demand. Pausing or stopping Game capture ends the inference worker. Native capture passes the selected region to recognition. Repeated identical images can skip recognition. The dictionary's paste and drop path uses a short-lived Tesseract process.
- **Audio.** Ordinary dictionary searches do not contact audio servers or Anki. Source indexes live on disk. The audio menu caches a bounded number of recording references. Playback loads the chosen recording and releases the player when it ends.
- **Review data.** Scheduled AnkiConnect refreshes can skip a full review import when the local collection and profile are unchanged. Manual refresh still requests fresh data.

Some memory remains available for reuse in Qt, WebEngine and the system allocator after a view closes. Compare the settled size after repeating the same workload. Immediate changes in a desktop memory graph alone cannot establish a leak.

## Repeat the measurements

After importing dictionaries, run the following from the project directory with the application environment activated.

```sh
DB="$HOME/.local/share/yomitan-goldendict/dictionaries.sqlite3"
python tools/benchmark_lookup.py "$DB" --repeats 11 --queries 先生 sensei 懐 hara あ そう せ 瞬く 読む '先?'
python tools/benchmark_renderer.py "$DB" --repeats 5 --queries 先生 読む 瞬く あ せ そう
```

Both tools open the dictionary read-only. The first compares the exact result rows from SQL and the cache. For the collection above, cached medians were 0.021–0.024 ms. The second uses a temporary profile with default appearance, so its initial memory and timing figures will differ from a customized desktop. Choose queries that have results in the enabled dictionaries. The tool reports first DOM insertion, warm DOM insertion, the second frame and memory per round.

## Capture measurements

With model weights already cached, a CPU test on eight changing Japanese frames measured 711 ms for the first recognition through the previous wrapper and 572 ms for the first direct MeikiOCR recognition. Subsequent frames took about 47 ms in both runs. The measured inference process settled near 339 MiB, down from 356 MiB. These are sample recognition times. Resolution, crop size, scan interval, capture transport, model and stability delay all affect end-to-end latency.

The [native capture test](ocr.md#native-capture-test) checks actual text, crop coordinates, process release, resume and shutdown. OBS and compositor behavior also need testing on the target desktop.
