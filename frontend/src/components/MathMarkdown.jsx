import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import 'katex/dist/katex.min.css';

const mathOptions = [rehypeKatex, { trust: false, maxExpand: 100, maxSize: 12 }];

export default function MathMarkdown({ remarkPlugins, ...props }) {
  return <ReactMarkdown remarkPlugins={[remarkMath, ...remarkPlugins]} rehypePlugins={[mathOptions]} {...props} />;
}
