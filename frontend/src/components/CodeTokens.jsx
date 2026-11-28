import React, { memo } from 'react';
import { common, createLowlight } from 'lowlight';

const highlighter = createLowlight(common);

function renderTokens(nodes) {
  return nodes.map((node, index) => node.type === 'text' ? node.value
    : <span key={index} className={node.properties.className?.join(' ')}>{renderTokens(node.children)}</span>);
}

export default memo(function CodeTokens({ language, text }) {
  if (!highlighter.registered(language)) return text;
  return renderTokens(highlighter.highlight(language, text).children);
});
