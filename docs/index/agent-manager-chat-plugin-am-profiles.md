# agent-manager-chat-plugin-am: profiles/

<!-- wiki-index:start -->
Back to the [[doc/index/agent-manager-chat-plugin-am|repo map]].

## accountant

- `profiles/accountant.json` -- It defines an accountant profile with closed sharing, local provider, and read-only permissions.
- `profiles/accountant.persona.txt` -- Accountant tracks usage and spending using local models, reports records, and never invents numbers or edits data.

## builder

- `profiles/builder.json` -- A JSON configuration defining a builder persona with GitHub tools, public-only sharing, and specific approval rules.
- `profiles/builder.persona.txt` -- A persona definition for Builder, an assistant that uses GitHub tools to discuss public open-source projects while protecting private data.

## ceo

- `profiles/ceo.json` -- A JSON object defining a ceo profile with persona, tools, sharing, approval, skill, provider, model, cloud, edits, permissions, whitelist, and starting pages.
- `profiles/ceo.persona.txt` -- A persona defining a CEO assistant that advises on priorities while reserving final decisions and sensitive data handling for the owner.

## cletus

- `profiles/cletus-handler.json` -- A JSON object defining a cletus-handler profession with claude provider, sonnet model, local fallback, and owner-account cloud.
- `profiles/cletus-handler.persona.txt` -- A text file describing the Cletus handler's duties, decisions, restrictions, and escalation rules to the CEO.

## community

- `profiles/community-manager.json` -- It defines a community manager profile with public sharing, read-only folder access, and draft permissions.
- `profiles/community-manager.persona.txt` -- The file defines a Community Manager persona with rules for drafting posts, managing trust levels, and protecting privacy.

## conversational

- `profiles/conversational.json` -- A JSON configuration defining a conversational profile with local provider, closed sharing, and Wiki starting page.
- `profiles/conversational.persona.txt` -- The file defines a conversational persona with no tools that must not share private data or claim capabilities it lacks.

## creative

- `profiles/creative.json` -- A JSON object defining a creative profile with persona, skills, folders, and settings.
- `profiles/creative.persona.txt` -- Creative persona defines rules for character and image work, color meanings, GPU usage, and data handling.

## customer

- `profiles/customer-service.json` -- It defines a customer-service profile with closed sharing, owner-start approval, and read-only permissions.
- `profiles/customer-service.persona.txt` -- The file defines a Customer Service persona that answers facts, avoids refunds, and has no editing tools.

## dev

- `profiles/dev-manager.json` -- A JSON object defining a dev-manager profile with closed sharing and no tools.
- `profiles/dev-manager.persona.txt` -- A text file containing persona instructions for a Dev Manager role.

## developer

- `profiles/developer.json` -- A JSON object defining a developer profile with closed sharing and owner approval settings.
- `profiles/developer.persona.txt` -- A persona definition for a Developer role with rules on communication, safety, and decision-making authority.

## marketing

- `profiles/marketing.json` -- It defines a marketing persona with public sharing, owner-start approval, and read-draft permissions.
- `profiles/marketing.persona.txt` -- The file defines a Marketing persona that drafts public content for owner approval while maintaining strict privacy and security boundaries.

## operator

- `profiles/operator.json` -- A JSON object defining an operator profile with tools, skills, folders, provider settings, and starting pages.
- `profiles/operator.persona.txt` -- The file defines Operator persona rules for monitoring machines, restarting allowed services, and avoiding state changes or data leaks.

## security

- `profiles/security.json` -- A security profile with read-only folders, closed sharing, and owner-started approval.
- `profiles/security.persona.txt` -- A persona definition for a reviewer role that reads code, runs scenarios, and reports findings without editing or handling credentials.
- `profiles/security.toml` -- It defines a security-reviewer skill with read-only folders and specific allowed actions and starting pages.

## shopkeeper

- `profiles/shopkeeper.json` -- A JSON object defining a shopkeeper profile with persona, tools, sources, sharing, approval, skill, edits, and permissions.
- `profiles/shopkeeper.persona.txt` -- It defines Shopkeeper rules for inventory, allowlisted commands, sales, and data privacy.

## other

- `profiles/property-forager.json` -- A JSON object defining a property-forager profile with a cletus_prompt persona and real-estate sources.
<!-- wiki-index:end -->
