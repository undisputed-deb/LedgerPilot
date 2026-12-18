package dev.ledgerpilot.payments;

import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
class AuditController {
    // An entry is broken if its link to the previous one or its own hash is wrong. Runs entirely in the DB.
    // ponytail: full walk on every call, and cutting entries off the tail is undetectable; checkpoint the head hash if that matters.
    private static final String VERIFY = """
            with chain as (
              select id, row_number() over w as n,
                     prev_hash is distinct from coalesce(lag(entry_hash) over w, 'GENESIS')
                     or entry_hash is distinct from ledger.audit_hash(prev_hash, actor, event, detail, created_at) as broken
              from ledger.audit_log window w as (order by id))
            select count(*) as total, min(n) filter (where broken) as bad_n, min(id) filter (where broken) as bad_id from chain
            """;

    private final JdbcClient db;

    AuditController(JdbcClient db) {
        this.db = db;
    }

    @GetMapping("/audit/verify")
    Map<String, Object> verify() {
        return db.sql(VERIFY).query((r, i) -> {
            Map<String, Object> out = new LinkedHashMap<>();
            Long badId = r.getObject("bad_id", Long.class);
            out.put("valid", badId == null);
            if (badId != null) out.put("first_invalid_id", badId);
            out.put("checked_entries", r.getLong(badId == null ? "total" : "bad_n"));
            return out;
        }).single();
    }
}
