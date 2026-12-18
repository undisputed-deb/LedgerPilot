package dev.ledgerpilot.payments;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.springframework.dao.OptimisticLockingFailureException;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
class TransactionController {
    private final TransactionRepository repo;

    TransactionController(TransactionRepository repo) {
        this.repo = repo;
    }

    @GetMapping("/health")
    Map<String, String> health() {
        return Map.of("status", "ok");
    }

    @GetMapping("/v1/transactions/{id}")
    Transaction get(@PathVariable String id) {
        return repo.find(id).orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "unknown transaction"));
    }

    @GetMapping("/v1/transactions")
    List<Transaction> list(@RequestParam(required = false) String status,
                           @RequestParam(defaultValue = "50") int limit) {
        return repo.list(status, Math.max(1, Math.min(limit, 200)));
    }

    @PostMapping("/v1/transactions/{id}/release-hold")
    JsonNode release(@PathVariable String id, @RequestHeader("Idempotency-Key") String key,
                     @RequestHeader(name = "X-Expected-Version", required = false) Long expectedVersion) {
        return apply(id, key, expectedVersion, "release_hold", Set.of("held"), "released");
    }

    @PostMapping("/v1/transactions/{id}/refund")
    JsonNode refund(@PathVariable String id, @RequestHeader("Idempotency-Key") String key,
                    @RequestHeader(name = "X-Expected-Version", required = false) Long expectedVersion) {
        return apply(id, key, expectedVersion, "refund", Set.of("approved", "released"), "refunded");
    }

    private JsonNode apply(String id, String key, Long expectedVersion, String action, Set<String> from, String to) {
        try {
            return repo.transition(id, key, expectedVersion, action, from, to);
        } catch (OptimisticLockingFailureException e) {
            // lost a race; if the winner used our key this is a retry and gets the same result
            return repo.replay(id, key, action).orElseThrow(StaleProposalException::new);
        }
    }

    @ExceptionHandler(StaleProposalException.class)
    @ResponseStatus(HttpStatus.CONFLICT)
    Map<String, String> stale() {
        return Map.of("error", "STALE_PROPOSAL", "message", "Transaction state changed since proposal was created.");
    }
}
