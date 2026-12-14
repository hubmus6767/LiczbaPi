/**
 * @file main.cpp
 * @brief Równoległe przybliżanie liczby pi metodą punktów środkowych.
 * @author Autor projektu
 * @date 2026
 */

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <exception>
#include <iomanip>
#include <iostream>
#include <limits>
#include <string>
#include <system_error>
#include <thread>
#include <vector>

namespace {

/**
 * @brief Wartość referencyjna liczby pi używana wyłącznie do wyznaczenia błędu.
 */
constexpr double PI_REFERENCE = 3.141592653589793238462643383279502884;

/**
 * @brief Parsuje dodatnią liczbę całkowitą z argumentu programu.
 * @param text Tekst przekazany w wierszu poleceń.
 * @param value Miejsce, w którym zostanie zapisany wynik.
 * @return true, jeżeli cały tekst jest poprawną dodatnią liczbą całkowitą.
 */
bool parse_positive_uint64(const char* text, std::uint64_t& value) {
    if (text == nullptr || *text == '\0') {
        return false;
    }

    const std::string input{text};
    const char* first = input.data();
    const char* last = first + input.size();
    const auto result = std::from_chars(first, last, value);

    return result.ec == std::errc{} && result.ptr == last && value > 0;
}

/**
 * @brief Oblicza całkę 4/(1+x^2) na przedziale [0, 1] metodą punktów środkowych.
 *
 * Przedział jest dzielony na równe części. Każdy wątek oblicza sumę dla
 * własnego, rozłącznego zakresu indeksów. Wyniki częściowe są zapisywane
 * do oddzielnych elementów wektora, a następnie sumowane przez wątek główny.
 *
 * @param intervals Liczba podprzedziałów całkowania.
 * @param thread_count Liczba uruchamianych wątków.
 * @param elapsed_seconds Czas wykonania mierzony od rozpoczęcia tworzenia
 *        wątków do zakończenia ich pracy.
 * @return Przybliżenie liczby pi.
 */
double calculate_pi(std::uint64_t intervals,
                    std::uint64_t thread_count,
                    double& elapsed_seconds) {
    const double step = 1.0 / static_cast<double>(intervals);
    std::vector<double> partial_sums(static_cast<std::size_t>(thread_count), 0.0);
    std::vector<std::thread> workers;
    workers.reserve(static_cast<std::size_t>(thread_count));

    const std::uint64_t base_size = intervals / thread_count;
    const std::uint64_t remainder = intervals % thread_count;

    const auto start = std::chrono::steady_clock::now();

    try {
        for (std::uint64_t thread_index = 0;
             thread_index < thread_count;
             ++thread_index) {

            // Pierwsze 'remainder' wątków otrzymują po jednym dodatkowym elemencie.
            const std::uint64_t begin =
                thread_index * base_size + std::min(thread_index, remainder);
            const std::uint64_t chunk_size =
                base_size + (thread_index < remainder ? 1ULL : 0ULL);
            const std::uint64_t end = begin + chunk_size;

            // Wyrażenie lambda przechwytuje wspólne dane przez referencję,
            // a indeks i granice zakresu przez wartość.
            workers.emplace_back([&, thread_index, begin, end]() {
                double local_sum = 0.0;

                for (std::uint64_t i = begin; i < end; ++i) {
                    const double x =
                        (static_cast<double>(i) + 0.5) * step;
                    local_sum += 4.0 / (1.0 + x * x);
                }

                // Każdy wątek zapisuje do innego elementu tablicy.
                partial_sums[static_cast<std::size_t>(thread_index)] = local_sum;
            });
        }
    } catch (...) {
        // Jeżeli utworzenie kolejnego wątku się nie powiedzie, kończymy
        // wcześniej uruchomione wątki przed ponownym zgłoszeniem wyjątku.
        for (std::thread& worker : workers) {
            if (worker.joinable()) {
                worker.join();
            }
        }
        throw;
    }

    for (std::thread& worker : workers) {
        worker.join();
    }

    double total_sum = 0.0;
    for (const double partial : partial_sums) {
        total_sum += partial;
    }

    const auto finish = std::chrono::steady_clock::now();
    elapsed_seconds =
        std::chrono::duration<double>(finish - start).count();

    return total_sum * step;
}

} // namespace

/**
 * @brief Punkt wejścia programu.
 * @param argc Liczba argumentów.
 * @param argv Tablica argumentów: liczba podprzedziałów i liczba wątków.
 * @return 0 w przypadku poprawnego zakończenia, wartość niezerowa przy błędzie.
 */
int main(int argc, char* argv[]) {
    if (argc != 3) {
        std::cerr
            << "Uzycie: " << argv[0]
            << " <liczba_podprzedzialow> <liczba_watkow>\n"
            << "Przyklad: " << argv[0] << " 100000000 8\n";
        return 1;
    }

    std::uint64_t intervals = 0;
    std::uint64_t thread_count = 0;

    if (!parse_positive_uint64(argv[1], intervals)) {
        std::cerr << "Blad: liczba podprzedzialow musi byc dodatnia liczba calkowita.\n";
        return 1;
    }

    if (!parse_positive_uint64(argv[2], thread_count)) {
        std::cerr << "Blad: liczba watkow musi byc dodatnia liczba calkowita.\n";
        return 1;
    }

    if (thread_count > intervals) {
        std::cerr << "Blad: liczba watkow nie moze byc wieksza od liczby podprzedzialow.\n";
        return 1;
    }

    if (thread_count > std::numeric_limits<std::size_t>::max()) {
        std::cerr << "Blad: liczba watkow jest zbyt duza dla tego systemu.\n";
        return 1;
    }

    try {
        double elapsed_seconds = 0.0;
        const double pi_approximation =
            calculate_pi(intervals, thread_count, elapsed_seconds);
        const double absolute_error =
            std::abs(pi_approximation - PI_REFERENCE);

        std::cout << std::setprecision(17)
                  << "PI=" << pi_approximation << '\n'
                  << "ABS_ERROR=" << absolute_error << '\n'
                  << "N=" << intervals << '\n'
                  << "THREADS=" << thread_count << '\n'
                  << "TIME_SECONDS=" << std::setprecision(9)
                  << elapsed_seconds << '\n';
    } catch (const std::exception& error) {
        std::cerr << "Blad podczas obliczen: " << error.what() << '\n';
        return 2;
    }

    return 0;
}
