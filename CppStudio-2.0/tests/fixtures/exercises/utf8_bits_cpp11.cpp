#include <bits/stdc++.h>
using namespace std;

int main()
{
    int n, k;
    cin >> n >> k;
    vector<int> a(n);
    for (int &x : a) cin >> x;
    sort(a.begin(), a.end());
    auto pick = [&](int idx) { return a[idx]; };
    cout << pick(k) << " " << to_string(a.front()) << endl;
    return 0;
}
