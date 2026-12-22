#include <iostream>
using namespace std;
using ll = long long;

int main()
{
    int n;
    cin >> n;
    ll sum = 0;
    for (int i = 0; i < n; ++i) {
        int x;
        cin >> x;
        sum += x;
    }
    cout << sum << endl; // 求和结果
    return 0;
}
