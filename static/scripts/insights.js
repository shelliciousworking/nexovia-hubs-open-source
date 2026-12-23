const search=document.getElementById('search-portfolios');
const portfolio=document.getElementById('portfolio');
search.addEventListener('input',()=>{
    const query=search.value.trim().toLowerCase();
    const matches=window.PortfolioUI.rankedSearch(Array.from(portfolio.options).filter(o=>o.value),query,o=>o.text);
    const visible=new Set(matches);
    for(const option of portfolio.options){
        option.hidden=Boolean(option.value)&&!visible.has(option);
    }
    const match=matches[0];
    portfolio.value=query&&match?match.value:'';
});
