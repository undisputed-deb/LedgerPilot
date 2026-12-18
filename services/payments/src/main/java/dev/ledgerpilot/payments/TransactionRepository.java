package dev.ledgerpilot.payments;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import org.springframework.data.domain.Limit;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Repository
class TransactionRepository {
    /** supabase/docs/risk-scoring.md: 86 and above is high risk. */
    private static final int MAX_RISK_SCORE = 85;

    private final Transactions transactions;
    private final JdbcClient db;
    private final ObjectMapper json;

    TransactionRepository(Transactions transactions, JdbcClient db, ObjectMapper json) {
        this.transactions = transactions;
        this.db = db;
        this.json = json;
    }

    Optional<Transaction> find(String id) {
        return transactions.findById(id);
    }

    List<Transaction> list(String status, int limit) {
        return transactions.search(status, Limit.of(limit));
    }

    /** The stored response for this key, if this exact action already ran. */
    Optional<JsonNode> replay(String id, String key, String action) {
        return db.sql("select response::text from ledger.idempotency_keys where key = :k and txn_id = :id and action = :a")
                .param("k", key).param("id", id).param("a", action).query(String.class).optional().map(this::read);
    }

    /** Moves a txn from one of {@code from} to {@code to}; same key replays the stored response. */
    @Transactional
    JsonNode transition(String id, String key, Long expectedVersion, String action, Set<String> from, String to) {
        Optional<JsonNode> prior = replay(id, key, action);
        if (prior.isPresent()) return prior.get();

        Transaction t = transactions.findById(id)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "unknown transaction"));
        if (expectedVersion != null && expectedVersion != t.version) throw new StaleProposalException();
        if (!from.contains(t.status)) {
            if (expectedVersion != null) throw new StaleProposalException();
            throw new ResponseStatusException(HttpStatus.CONFLICT, action + " not allowed from status " + t.status);
        }
        if (t.riskScore > MAX_RISK_SCORE) throw new StaleProposalException();

        t.status = to;
        transactions.saveAndFlush(t); // fails here if another writer bumped the version first
        JsonNode body = json.valueToTree(t);
        try {
            db.sql("insert into ledger.idempotency_keys(key, txn_id, action, response) values (:k, :id, :a, cast(:r as jsonb))")
                    .param("k", key).param("id", id).param("a", action).param("r", body.toString()).update();
        } catch (org.springframework.dao.DuplicateKeyException e) { // key reused for another txn/action
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Idempotency-Key already used");
        }
        return body;
    }

    private JsonNode read(String s) {
        try { return json.readTree(s); } catch (Exception e) { throw new IllegalStateException(e); }
    }
}
