"""Documentation sites by the technology a query names. Each had an llms.txt in December 2026."""

from .compact import WORD

TOPICS = {
    "react": "react.dev",
    "nextjs": "nextjs.org/docs",
    "next js": "nextjs.org/docs",
    "vue": "vuejs.org",
    "vuejs": "vuejs.org",
    "nuxt": "nuxt.com",
    "sveltekit": "svelte.dev/docs/kit",
    "vite": "vite.dev",
    "vitest": "vitest.dev",
    "shadcn": "ui.shadcn.com",
    "tanstack": "tanstack.com",
    "expo": "docs.expo.dev",
    "bun": "bun.com/docs",
    "deno": "docs.deno.com",
    "hono": "hono.dev",
    "zod": "zod.dev",
    "drizzle": "orm.drizzle.team",
    "prisma": "www.prisma.io/docs",
    "turborepo": "turborepo.dev",
    "supabase": "supabase.com",
    "cloudflare": "developers.cloudflare.com",
    "vercel": "vercel.com",
    "docker": "docs.docker.com",
    "github": "docs.github.com",
    "stripe": "docs.stripe.com",
    "redis": "redis.io",
    "uv": "docs.astral.sh/uv",
    "ruff": "docs.astral.sh/ruff",
    "pydantic": "docs.pydantic.dev/latest",
    "langchain": "docs.langchain.com",
    "langgraph": "docs.langchain.com",
    "claude code": "code.claude.com/docs",
    "claude": "platform.claude.com",
    "openai": "developers.openai.com",
    "mcp": "modelcontextprotocol.io",
}
# For the list that the desktop offers after docs:
SITES = tuple(dict.fromkeys((*TOPICS.values(), "svelte.dev/docs/svelte", "ai.pydantic.dev")))


def known(query):
    """The site for a query, its technology and the other words, or empty strings."""
    text = f" {' '.join(WORD.findall(query.casefold()))} "
    for name in sorted(TOPICS, key=len, reverse=True):
        if f" {name} " in text:
            rest = " ".join(text.replace(f" {name} ", " ").split())
            return (TOPICS[name], name, rest) if rest else ("", "", "")
    return "", "", ""
