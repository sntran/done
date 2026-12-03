const port = Number(Deno.args[0] ?? 8000);
Deno.serve({ hostname: "127.0.0.1", port }, (request) => {
  return Response.json({
    runtime: "dOne",
    path: new URL(request.url).pathname,
  });
});
