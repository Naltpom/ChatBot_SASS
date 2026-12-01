import React from 'react'
import { Composition } from 'remotion'
import { FPS, Guide, guideDuration } from './Guide'
import { POSTS, POST_DURATION, POST_FPS, Post } from './Post'

export const Root: React.FC = () => (
  <>
    <Composition id="Guide" component={Guide} width={1920} height={1080} fps={FPS} durationInFrames={guideDuration} />
    {/* Vidéos d'exemple à publier pendant la démo (verticales, 10 s). */}
    {POSTS.map(p => (
      <Composition key={p.id} id={p.id} component={Post} width={1080} height={1920} fps={POST_FPS}
                   durationInFrames={POST_DURATION} defaultProps={p.props} />
    ))}
  </>
)
