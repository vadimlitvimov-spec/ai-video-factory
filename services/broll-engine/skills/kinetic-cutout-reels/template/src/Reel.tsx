import React from "react";
import { AbsoluteFill } from "remotion";
import { ChannelCanvas } from "./lib/ChannelTheme";
import { EditorialPhrase } from "./lib/Editorial";
import { CornerWatermark } from "./lib/InsiderDevices";

export const FPS = 30;
export const REEL_FRAMES = 300;

export const Reel: React.FC = () => (
  <AbsoluteFill>
    <ChannelCanvas grid="plus" />
    <CornerWatermark opacity={0.11} size={0.4} corners={["tl", "br"]} />
    <EditorialPhrase
      y={0.46}
      lines={[
        [
          { text: "Замените", at: 4, tone: "light" },
          { text: "src/Reel.tsx", at: 14, tone: "coralMarker" },
        ],
      ]}
    />
  </AbsoluteFill>
);
