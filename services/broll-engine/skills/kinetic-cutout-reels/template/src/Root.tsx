import React from "react";
import { Composition } from "remotion";
import { Reel, REEL_FRAMES, FPS } from "./Reel";

export const Root: React.FC = () => (
  <>
    <Composition id="Reel" component={Reel} durationInFrames={REEL_FRAMES} fps={FPS} width={1080} height={1920} />
    <Composition id="ReelPreview" component={Reel} durationInFrames={REEL_FRAMES} fps={FPS} width={540} height={960} />
  </>
);
