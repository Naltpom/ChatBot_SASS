import React from 'react'
import { Composition } from 'remotion'
import { FPS, Guide, guideDuration } from './Guide'

export const Root: React.FC = () => (
  <Composition id="Guide" component={Guide} width={1920} height={1080} fps={FPS} durationInFrames={guideDuration} />
)
