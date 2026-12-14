"""Server media runtime: measure every stored native frame, without visual interpretation."""
import json
import sys
from pathlib import Path


def main():
    import cv2
    import numpy as np
    cv2.setNumThreads(2)
    base, manifest, output = map(Path, sys.argv[1:])
    source = json.loads(manifest.read_text()); previous = None; history = []; rows = []
    for frame in source['frames']:
        image = cv2.imread(str(base/frame['image']['path']), cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise ValueError('Cannot measure source frame '+str(frame['id']))
        image = cv2.GaussianBlur(image, (3, 3), 0)
        if previous is None:
            mean = fraction = local = jump = 0.
        else:
            difference = cv2.absdiff(image, previous)
            tiles = cv2.resize(difference.astype(np.float32), (12, 20), interpolation=cv2.INTER_AREA)
            mean = float(difference.mean()); fraction = float((difference > 24).mean())
            local = float(tiles.max())
            baseline = np.median(history[-5:], axis=0) if history else np.zeros_like(tiles)
            jump = float(np.maximum(tiles-baseline, 0).max())
            history.append(tiles)
            if len(history) > 5: history.pop(0)
        rows.append({'id':frame['id'], 'pts':frame['pts'], 'mean':round(mean, 4),
                     'changed_fraction':round(fraction, 5), 'local':round(local, 4), 'local_jump':round(jump, 4)})
        previous = image
    output.write_text(json.dumps({'source_sha256':source['source_sha256'], 'measured_frames':len(rows),
                                 'method':'native_gray_blur3_diff_grid12x20_v1', 'frames':rows}))


if __name__ == '__main__': main()
