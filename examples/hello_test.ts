Deno.test("TypeScript arithmetic", () => {
  const answer: number = 6 * 7;
  if (answer !== 42) throw new Error("wrong answer");
});

Deno.test("promise jobs", async () => {
  if (await Promise.resolve("dOne") !== "dOne") throw new Error("wrong result");
});
