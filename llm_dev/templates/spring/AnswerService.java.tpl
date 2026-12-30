package dev.llm.starter;

import java.time.Duration;
import java.util.ArrayDeque;
import java.util.List;
import java.util.regex.Pattern;
import org.springframework.stereotype.Service;

@Service
public class AnswerService {
    public record Answer(String answer, List<String> sources, String mode) {}
    private record Passage(String id, List<String> words, String text) {}

    // Restrict the collection by server-side permissions before retrieval.
    private static final List<Passage> PUBLIC = List.of(
        new Passage("hours", List.of("운영 시간", "운영시간", "개관"),
            "평일 운영 시간은 09:00부터 18:00까지입니다."),
        new Passage("loans", List.of("대출", "빌리"),
            "1인당 최대 5권을 14일 동안 대출할 수 있습니다."),
        new Passage("returns", List.of("반납", "돌려"),
            "휴관일에는 정문 옆 무인 반납함을 이용하세요.")
    );
    private static final Pattern PII = Pattern.compile(
        "[\\w.+-]{1,64}@[\\w.-]+\\.[A-Za-z]{2,}|01[016789][- ]?\\d{3,4}[- ]?\\d{4}|\\d{6}-?[1-8]\\d{6}"
    );
    private final ArrayDeque<Long> requests = new ArrayDeque<>();

    String maskPii(String text) {
        return PII.matcher(text).replaceAll("[가림]");
    }

    synchronized boolean withinRateLimit() {
        long now = System.nanoTime();
        while (!requests.isEmpty() && now - requests.peekFirst() >= Duration.ofMinutes(1).toNanos()) {
            requests.removeFirst();
        }
        if (requests.size() >= 60) return false;
        requests.addLast(now);
        return true;
    }

    Answer answer(String question) {
        String query = maskPii(question);
        for (Passage passage : PUBLIC) {
            if (passage.words().stream().anyMatch(query::contains)) {
                return new Answer(passage.text(), List.of(passage.id()), "retrieval");
            }
        }
        return new Answer("자료에서 확인할 수 없습니다.", List.of(), "no_evidence");
    }
}
