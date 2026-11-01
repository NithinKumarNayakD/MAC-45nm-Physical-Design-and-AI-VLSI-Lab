module paper_h_mult_structural_8bit (
    input  signed [7:0] a,
    input  signed [7:0] b,
    output signed [15:0] product
);

    integer i;
    integer j;

    reg [15:0] positive_part;
    reg [15:0] negative_a;
    reg [15:0] negative_b;
    reg [15:0] sign_sign;

    /*
       Modified Baugh-Wooley partial-product generation
    */

    always @(*) begin

        positive_part = 16'b0;
        negative_a    = 16'b0;
        negative_b    = 16'b0;
        sign_sign     = 16'b0;

        // Positive partial products
        for (i = 0; i < 7; i = i + 1) begin
            for (j = 0; j < 7; j = j + 1) begin
                if (a[i] & b[j])
                    positive_part =
                    positive_part + (16'b1 << (i+j));
            end
        end

        // Negative contribution from a[7]
        for (j = 0; j < 7; j = j + 1) begin
            if (a[7] & b[j])
                negative_a =
                negative_a + (16'b1 << (j+7));
        end

        // Negative contribution from b[7]
        for (i = 0; i < 7; i = i + 1) begin
            if (a[i] & b[7])
                negative_b =
                negative_b + (16'b1 << (i+7));
        end

        // Sign × sign contribution
        if (a[7] & b[7])
            sign_sign = 16'b0100_0000_0000_0000;

    end

    wire [15:0] corrected_negative_a;
    wire [15:0] corrected_negative_b;

    assign corrected_negative_a =
        (~negative_a) + 16'd1;

    assign corrected_negative_b =
        (~negative_b) + 16'd1;

    assign product =
        positive_part +
        corrected_negative_a +
        corrected_negative_b +
        sign_sign;

endmodule