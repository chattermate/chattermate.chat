// What a real provider refuses: a structured reply or tool call whose JSON doesn't
// match the schema the backend sent. Groq checks every tool call against its
// parameters and answers 400 (prod 2026-12-08: a made-up `lead_preferred_demo_time`
// field), and OpenAI's strict json_schema never produces such JSON. Without this
// check a scripted reply with a field the schema lacks passed here and only failed
// in production.
//
// Covers the keywords ChatterMate's schemas use: type, enum, properties, required,
// additionalProperties, items, $ref and anyOf/oneOf/allOf.

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type JsonSchema = { [key: string]: any }

export function resolveRef(schema: JsonSchema, root: JsonSchema): JsonSchema {
  if (typeof schema.$ref !== 'string') return schema
  const path = schema.$ref.replace(/^#\//, '').split('/')
  return path.reduce((node: JsonSchema, key: string) => node?.[key], root) ?? {}
}

function typeOf(value: unknown): string {
  if (value === null) return 'null'
  if (Array.isArray(value)) return 'array'
  if (typeof value === 'number') return Number.isInteger(value) ? 'integer' : 'number'
  return typeof value
}

function typeMatches(value: unknown, type: string): boolean {
  const actual = typeOf(value)
  return actual === type || (type === 'number' && actual === 'integer')
}

/** Every way `value` breaks `schema`, as "path: problem" lines; empty when it fits. */
export function schemaErrors(value: unknown, rawSchema: JsonSchema, root: JsonSchema = rawSchema, path = '$'): string[] {
  const schema = resolveRef(rawSchema, root)
  const variants = schema.anyOf ?? schema.oneOf
  if (Array.isArray(variants)) {
    const fits = variants.some((v: JsonSchema) => schemaErrors(value, v, root, path).length === 0)
    return fits ? [] : [`${path}: matches none of the allowed shapes`]
  }
  if (Array.isArray(schema.allOf)) return schema.allOf.flatMap((v: JsonSchema) => schemaErrors(value, v, root, path))

  if (schema.type) {
    const types: string[] = Array.isArray(schema.type) ? schema.type : [schema.type]
    if (!types.some((t) => typeMatches(value, t))) return [`${path}: expected ${types.join(' | ')}, got ${typeOf(value)}`]
  }
  if (Array.isArray(schema.enum) && !schema.enum.includes(value)) return [`${path}: ${JSON.stringify(value)} is not one of the allowed values`]

  if (typeOf(value) === 'array' && schema.items) {
    return (value as unknown[]).flatMap((item, i) => schemaErrors(item, schema.items, root, `${path}[${i}]`))
  }
  if (typeOf(value) !== 'object') return []

  const object = value as Record<string, unknown>
  const properties: Record<string, JsonSchema> = schema.properties ?? {}
  const errors: string[] = []
  for (const key of schema.required ?? []) {
    if (!(key in object)) errors.push(`${path}: missing required '${key}'`)
  }
  for (const [key, child] of Object.entries(object)) {
    if (key in properties) errors.push(...schemaErrors(child, properties[key], root, `${path}.${key}`))
    else if (schema.additionalProperties === false) errors.push(`${path}: additionalProperties '${key}' not allowed`)
  }
  return errors
}
