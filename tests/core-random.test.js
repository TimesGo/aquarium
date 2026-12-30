import { describe, it, expect, vi, afterEach } from 'vitest';
import { random, seedRandom, setRandomSource, isSeeded, makeRng } from '../desktop/src/core/random.js';
import { rand } from '../desktop/src/core/utils.js';

afterEach(() => { seedRandom(null); vi.restoreAllMocks(); });

describe('模拟随机源', () => {
  it('种子：同种子同序列、不吃 Math.random；null 回到 Math.random；setRandomSource 返回旧源', () => {
    const spy = vi.spyOn(Math, 'random');
    seedRandom(42);
    const a = Array.from({ length: 5 }, random);
    seedRandom(42);
    expect(Array.from({ length: 5 }, random)).toEqual(a);
    expect(spy).not.toHaveBeenCalled();
    const prev = setRandomSource(() => 0.5);
    expect(rand(10)).toBe(5);
    setRandomSource(prev);
    seedRandom(null);
    expect(isSeeded()).toBe(false);
  });

  it('局部种子可复现且不受全局随机源影响，换种子后序列不同', () => {
    const a = makeRng(42), b = makeRng(42), c = makeRng(43);
    const xs = Array.from({ length: 50 }, a);
    seedRandom(1); random(); random();
    expect(Array.from({ length: 50 }, b)).toEqual(xs);
    expect(Array.from({ length: 50 }, c)).not.toEqual(xs);
    expect(xs.every(x => x >= 0 && x < 1)).toBe(true);
  });
});
